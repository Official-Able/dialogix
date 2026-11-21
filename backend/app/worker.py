import asyncio
import logging
import json
from datetime import datetime, timezone

from app import models
from app.core.database import SessionLocal
from app.email_worker import process_email_outbox
from app.maintenance import purge_expired_operational_data
from app.scheduled_delivery import dispatch_due_messages

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("dialogix.worker")


async def run() -> None:
    logger.info("Dialogix durable worker started")
    cycles = 0
    while True:
        try:
            await process_email_outbox()
            await dispatch_due_messages()
            with SessionLocal() as db:
                heartbeat = db.get(models.ServiceHeartbeat, "dialogix-worker")
                if heartbeat:
                    heartbeat.updated_at = datetime.now(timezone.utc); heartbeat.details_json = json.dumps({"status": "running"})
                else:
                    db.add(models.ServiceHeartbeat(name="dialogix-worker", details_json=json.dumps({"status": "running"})))
                db.commit()
            if cycles % 720 == 0:
                purge_expired_operational_data()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Worker cycle failed")
        cycles += 1
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(run())
