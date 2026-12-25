from app.celery_app import app


def test_each_queue_only_gets_its_own_jobs() -> None:
    queues = app.amqp.queues
    assert {name: (q.exchange.name, q.routing_key) for name, q in queues.items()} == {
        "images": ("images", "images"),
        "suggestions": ("suggestions", "suggestions"),
        "illustrations": ("illustrations", "illustrations"),
        "feedback": ("feedback", "feedback"),
    }
