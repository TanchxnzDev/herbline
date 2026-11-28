from django.apps import AppConfig
from django.db.models.signals import post_migrate, pre_migrate


class AiAnalystConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.ai_analyst"
    verbose_name = "ถาม AI"

    def ready(self):
        from . import reporting_views

        # sender=self: ให้ทำครั้งเดียวต่อการ migrate (สัญญาณนี้ยิงทุกแอป)
        pre_migrate.connect(reporting_views.drop_before_migrate, sender=self, dispatch_uid="rpt_views_drop")
        post_migrate.connect(reporting_views.create_after_migrate, sender=self, dispatch_uid="rpt_views_create")
