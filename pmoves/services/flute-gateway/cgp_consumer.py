import asyncio
import json
import logging
import os
from services.common.env import get_secret
from services.common.nats_client import redact_url, redact_url_in_text
from typing import Any, Dict
from nats.aio.client import Client as NATS
from chit_signing import verify_cgp
from geometry_bridge import cgp_subject

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

_STRICT_MODE = bool(get_secret("CHIT_SIGNING_KEY") or get_secret("CHIT_PASSPHRASE"))

async def main():
    nc = NATS()
    nats_url = os.environ.get("NATS_URL", "nats://localhost:4222")
    try:
        await nc.connect(nats_url)
        logger.info(f"Connected to NATS at {redact_url(nats_url)}")
    except Exception as e:
        logger.error(f"Failed to connect to NATS: {redact_url_in_text(e)}")
        return

    async def message_handler(msg):
        subject = msg.subject
        data = msg.data.decode()
        logger.info(f"Received message on {subject}")

        try:
            payload: Dict[str, Any] = json.loads(data)

            is_valid = verify_cgp(payload)
            if not is_valid:
                if _STRICT_MODE:
                    logger.warning("Dropping packet: signature invalid and CHIT signing is configured.")
                    return
                logger.warning("Packet signature invalid or missing (strict mode off — forwarding).")

            decoded_event = {
                "source_spec": payload.get("spec"),
                "super_nodes": payload.get("super_nodes", []),
                "control_plane": payload.get("control_plane", {})
            }

            publish_subject = os.environ.get("FLUTE_CGP_DECODED_SUBJECT", "geometry.packet.decoded.v1")
            await nc.publish(publish_subject, json.dumps(decoded_event).encode())
            logger.info(f"Successfully decoded and published to {publish_subject}")

        except json.JSONDecodeError:
            logger.error("Failed to decode JSON from message.")
        except Exception as e:
            logger.error(f"Error processing message: {e}")

    subscribe_subject = cgp_subject()
    await nc.subscribe(subscribe_subject, cb=message_handler)
    logger.info(f"Subscribed to {subscribe_subject}")

    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down consumer...")
    finally:
        await nc.drain()

if __name__ == "__main__":
    asyncio.run(main())
