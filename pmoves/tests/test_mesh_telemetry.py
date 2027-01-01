"""Offline tests of the actual v2 publisher → registry → read-only preview path."""

import asyncio
import importlib.util
import json
import sys
from pathlib import Path
import time
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import yaml

from pmoves.services import resource_detector
from pmoves.services.node_registry.api import NodeRegistryAPI
from pmoves.services.node_registry.registry import NodeRegistry, SUBJECTS, timestamp_from_announcement
from pmoves.services.resource_detector import telemetry
from pmoves.tools import mesh_preview, mesh_profile

ROOT = Path(__file__).resolve().parents[2]


class MeshTelemetryTests(unittest.IsolatedAsyncioTestCase):
    """No live mesh, credential, model or broker is needed."""

    def setUp(self):
        """Load the standalone agent with isolated dependencies and an explicit identity."""
        self.frame = dict(observed_at=int(time.time()), memory_mb=7619, available_memory_mb=3120,
                          cpu_threads=6, idle_cpu_estimate=2, orin_gpu_load=72)
        spec = importlib.util.spec_from_file_location('mesh_agent', ROOT / 'pmoves/services/mesh-agent/main.py')
        self.agent = importlib.util.module_from_spec(spec)
        self.modules = {'nats': SimpleNamespace(), 'requests': SimpleNamespace(),
                        'resource_detector': resource_detector, 'resource_detector.telemetry': telemetry,
                        'aiohttp': SimpleNamespace(web=SimpleNamespace(json_response=lambda obj, **kw: obj))}
        with patch.dict(sys.modules, self.modules), patch.dict('os.environ', {'NODE_NAME': 'spark'}, clear=True):
            spec.loader.exec_module(self.agent)

    def test_opt_in(self):
        """A missing opt-in, undeclared identity or failed probe sends no telemetry."""
        for env in ({}, {'NODE_NAME': 'spark'}, {'PMOVES_MESH_TELEMETRY': '1'}):
            with patch.dict('os.environ', env, clear=True):
                self.assertEqual(self.agent.capacity_observation(), {})
        with patch.dict('os.environ', {'NODE_NAME': 'spark', 'PMOVES_MESH_TELEMETRY': '1'}, clear=True), \
                patch.dict(sys.modules, self.modules), patch.object(telemetry, 'sample', side_effect=OSError):
            self.assertEqual(self.agent.capacity_observation(), {})

    def test_validation(self):
        """Reject replay and bogus counters; no unrecognized values reach the registry."""
        now = self.frame['observed_at']
        for update in ({'observed_at': now - 61}, {'observed_at': now + 1}, {'memory_mb': 3},
                       {'idle_cpu_estimate': True}, {'orin_gpu_load': 1001}, {'available_memory_mb': -1}):
            self.assertIsNone(telemetry.validated(self.frame | update, now, 60))
        self.assertEqual(telemetry.validated(self.frame | {'unexpected': 'ignored'}, now, 60), self.frame)
        self.assertEqual(timestamp_from_announcement({'ts': 0}), datetime(1970, 1, 1))

    async def test_wire(self):
        """Run one real announcement cycle and ensure observations never become work offers."""
        registry = NodeRegistry()
        registry._js = SimpleNamespace(subscribe=AsyncMock())
        await registry._subscribe_announce()
        receive = registry._js.subscribe.call_args.kwargs['cb']
        nc = SimpleNamespace(publish=AsyncMock())
        with patch.dict(sys.modules, self.modules), \
                patch.dict('os.environ', {'NODE_NAME': 'spark', 'PMOVES_MESH_TELEMETRY': '1'}, clear=True), \
                patch.object(self.agent, 'get_mesh_host', return_value='test'), \
                patch.object(self.agent, 'get_tailscale_ip', return_value=None), \
                patch.object(self.agent, 'register_with_service_registry', return_value=True), \
                patch.object(telemetry, 'sample', return_value=self.frame), \
                patch.object(asyncio, 'sleep', side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                await self.agent.announce_loop(nc)
        calls = nc.publish.await_args_list
        self.assertEqual(len(calls), 2)
        self.assertNotIn('capacity_preview', json.loads(calls[0].args[1]))
        self.assertEqual(calls[1].args[0], SUBJECTS['announce_v2'])
        for call in calls:
            await receive(SimpleNamespace(subject=call.args[0], data=call.args[1]))
        record = await registry.storage.get('spark')
        self.assertEqual(record.capacity_preview, self.frame)
        self.assertEqual(record.capabilities.available_memory_mb, 0)
        self.assertIsNone(await registry.find_best_node(1, 1024))
        with patch.dict(sys.modules, self.modules):
            response = await NodeRegistryAPI(registry)._handle_list_nodes(SimpleNamespace(query={}))
        row = response['nodes'][0]
        result = mesh_preview.assess(row, None, datetime.now(timezone.utc))
        self.assertIn('held: no resource lease', result)
        self.assertIn('3120 MiB', result)
        record.status = 'draining'
        await receive(SimpleNamespace(subject=calls[0].args[0], data=calls[0].args[1]))
        self.assertIsNone(record.capacity_preview)
        self.assertEqual(record.status, 'draining')
        self.assertEqual(await registry.storage.query(), [])

    def test_window(self):
        """Measure host pressure without claiming an isolated workflow peak."""
        with patch.object(mesh_profile, 'sample', side_effect=[self.frame, self.frame | {'available_memory_mb': 1800}]), \
                patch.object(time, 'monotonic', side_effect=[0, 0, 1, 1]), patch.object(time, 'sleep'):
            data = mesh_profile.observe(1)
        self.assertEqual(data['observed_drop_mb'], 1320)
        self.assertEqual(data['sample_count'], 2)
        self.assertIn('host pressure only', data['scope'])

    def test_overlay(self):
        """Telemetry is an explicit overlay, not a privileged host mount."""
        doc = yaml.safe_load((ROOT / 'pmoves/docker-compose.mesh-telemetry.yml').read_text(encoding='utf-8'))
        agent = doc['services']['mesh-agent']
        self.assertIn(':?', agent['environment']['NODE_NAME'])
        self.assertTrue(agent['volumes'][0]['read_only'])
        self.assertEqual(agent['volumes'][0]['source'], './services/resource_detector')
