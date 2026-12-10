from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.catalog"
    verbose_name = "สินค้า"

    def ready(self):
        from apps.catalog import signals  # noqa: F401
