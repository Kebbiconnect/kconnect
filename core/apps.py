from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        # §63: public-cache invalidation on public-content writes.
        from .public_cache import register_invalidation
        register_invalidation()
