from django.apps import AppConfig, apps
from django.db.models.signals import post_migrate


def _sync_roles_after_last_app(sender, **kwargs):
    """
    สิทธิ์ของแต่ละแอปถูกสร้างตอน post_migrate ของแอปนั้น จึงต้องตั้งบทบาทหลังแอปสุดท้าย
    (ถ้าผูกกับแอป dashboard ตรง ๆ แอปที่อยู่หลัง dashboard ใน INSTALLED_APPS จะยังไม่มีสิทธิ์ให้ตั้ง)
    """
    with_models = [cfg for cfg in apps.get_app_configs() if cfg.models_module is not None]
    if with_models and sender is with_models[-1]:
        from .roles import sync_roles

        sync_roles(**kwargs)


class DashboardConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dashboard"
    verbose_name = "หลังบ้าน"

    def ready(self):
        post_migrate.connect(_sync_roles_after_last_app, dispatch_uid="dashboard_sync_roles")
