"""Exercise the registry read contract without a broker or real worker."""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from pmoves.services.node_registry.api import NodeRegistryAPI
from pmoves.services.node_registry.registry import capabilities_from_announcement
from pmoves.services.node_registry.storage import InMemoryNodeStore
from pmoves.tools import mesh_preview as mesh


class MeshPreviewTests(unittest.IsolatedAsyncioTestCase):
    """Use real registry records; fake only the HTTP and NATS transports."""

    async def asyncSetUp(self):
        """Create a simulated unified-memory worker with an explicit dynamic offer."""
        self.now = datetime.now(timezone.utc)
        store = InMemoryNodeStore()
        caps = capabilities_from_announcement(dict(
            node='spark', cpu_cores=6, memory_mb=8192, available_memory_mb=4200,
            available_cpu_slots=2, available_gpu_slots=1, gpu_models=['fixture'],
            timestamp=self.now.isoformat(), gpu_vram_gb=8))
        await store.register(caps)
        registry = SimpleNamespace(storage=store, _running=True, _nc=SimpleNamespace(is_connected=True))
        api = NodeRegistryAPI(registry)
        web = SimpleNamespace(json_response=lambda data, **kwargs: data)
        with patch.dict(sys.modules, {'aiohttp': SimpleNamespace(web=web)}):
            self.health = await api._handle_healthz(None)
            self.row = (await api._handle_list_nodes(SimpleNamespace(query={})))['nodes'][0]
        self.now = datetime.now(timezone.utc)
        self.request = mesh.WorkRequest('fixture', 'inference', 'local', 1, 4000, 1,
                                        metadata={'memory_layout': 'unified'})

    def test_registry_contract(self):
        """Use the real nested CPU model and convert GB to MiB only once."""
        self.assertEqual(self.health['status'], 'healthy')
        self.assertEqual(self.row['cpu_cores'], 6)
        self.assertEqual(self.row['total_gpu_vram_mb'], 8192)
        self.assertIn('budget fit only', mesh.assess(self.row, self.request, self.now))
        self.request.required_ram_mb = 8000
        self.assertIn('insufficient', mesh.assess(self.row, self.request, self.now))

    def test_lease(self):
        """Renewed presence alone, draining, or an empty capacity report cannot qualify."""
        for update in ({'status': 'busy'}, {'is_draining': True}, {'available_memory_mb': 0},
                       {'capacity_timestamp': (self.now - timedelta(seconds=65)).isoformat()},
                       {'last_heartbeat': (self.now + timedelta(seconds=1)).isoformat()}):
            self.assertTrue(mesh.assess(self.row | update, self.request, self.now).startswith('held:'))

    def test_discrete(self):
        """Do not substitute advertised total VRAM for available VRAM."""
        self.request.metadata['memory_layout'] = 'discrete'
        self.request.required_vram_mb = 100
        self.assertIn('insufficient', mesh.assess(self.row, self.request, self.now))

    def test_discrete_requires_per_device_budget(self):
        """Two 16 GiB devices cannot prove a 24 GiB single-device fit."""
        self.request.metadata['memory_layout'] = 'discrete'
        self.request.required_vram_mb = 24576
        card = self.row | {'available_vram_mb': 32768, 'total_gpu_vram_mb': 32768}
        self.assertIn('budget fit only', mesh.assess(card, self.request, self.now))
        for update in ({'gpu_count': 2, 'available_gpu_slots': 2}, {'gpu_count': 2},
                       {'gpu_count': None}, {'gpu_count': True}, {'available_gpu_slots': 2},
                       {'total_gpu_vram_mb': 16384}):
            with self.subTest(update=update):
                self.assertIn('held:', mesh.assess(card | update, self.request, self.now))

    def test_mesh(self):
        """Duplicate offers, vetoes and unbound nodes do not inflate available supply."""
        rows = [self.row, self.row, self.row | {'node_id': 'pmoves-nano-1'},
                self.row | {'node_id': 'unknown-device'}]
        with patch.object(mesh, 'get_local', side_effect=[self.health, {'nodes': rows}]):
            result = '\n'.join(mesh.preview(self.request))
        self.assertIn('ambiguous', result)
        self.assertIn('scheduling disabled', result)
        self.assertIn('1 unbound', result)
        self.assertNotIn('unknown-device', result)
        self.assertNotIn('budget fit', result)

    def test_offline(self):
        """Local connection failure is not global absence."""
        with patch.object(mesh, 'get_local', side_effect=ConnectionRefusedError):
            self.assertIn('remote capacity unknown', mesh.preview()[0])
