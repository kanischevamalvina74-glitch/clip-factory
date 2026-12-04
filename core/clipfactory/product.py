"""Параметры продукта. Платежей в MVP нет — только заготовка для будущей веб-версии."""

PRODUCT = {
    "name": "Clip Factory",
    "editions": {
        "desktop": {"free": True, "limit_videos": None},
        # Веб-версия (этап 3): пробный доступ на 2 видео, дальше платный.
        "web": {"trial_videos": 2, "price": None, "currency": None, "payments_enabled": False},
    },
}
