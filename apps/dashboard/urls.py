from django.urls import path

from .views import billing, content, line, members, orders, privacy, products, reports, stock, users

app_name = "dashboard"

urlpatterns = [
    path("orders/", orders.order_list, name="orders"),
    path("orders/bulk/", orders.order_bulk, name="order_bulk"),
    path("orders/<int:pk>/", orders.order_detail, name="order_detail"),
    path("orders/<int:pk>/status/", orders.order_status, name="order_status"),
    path("orders/<int:pk>/tracking/", orders.order_tracking, name="order_tracking"),
    path("orders/<int:pk>/print/", orders.order_print_one, name="order_print"),

    path("orders/<int:order_id>/receipt/", billing.issue_receipt, name="issue_receipt"),
    path("orders/<int:order_id>/tax-invoice/", billing.issue_tax_invoice, name="issue_tax_invoice"),
    path("documents/", billing.document_list, name="documents"),
    path("documents/<int:pk>/", billing.document_detail, name="document_detail"),
    path("documents/<int:pk>/pdf/", billing.document_pdf, name="document_pdf"),
    path("settings/company/", billing.company_settings, name="company_settings"),
    path("privacy/", privacy.request_list, name="privacy"),
    path("privacy/<int:pk>/", privacy.request_detail, name="privacy_detail"),
    path("privacy/<int:pk>/export/", privacy.request_export, name="privacy_export"),
    path("privacy/<int:pk>/anonymize/", privacy.request_anonymize, name="privacy_anonymize"),
    path("privacy/<int:pk>/close/", privacy.request_close, name="privacy_close"),

    path("products/", products.product_list, name="products"),
    path("products/new/", products.product_edit, name="product_new"),
    path("products/bulk/", products.product_bulk, name="product_bulk"),
    path("products/quick-save/", products.product_quick_save, name="product_quick_save"),
    path("products/<int:pk>/", products.product_edit, name="product_edit"),
    path("products/images/<int:image_id>/delete/", products.product_image_delete, name="product_image_delete"),
    path("products/<int:pk>/stock/", stock.stock_adjust, name="stock_adjust"),
    path("stock/", stock.stock_history, name="stock"),
    path("stock/receive/", stock.stock_receive, name="stock_receive"),

    path("members/", members.member_list, name="members"),
    path("members/<int:pk>/", members.member_detail, name="member_detail"),
    path("members/<int:pk>/status/", members.member_status, name="member_status"),

    path("content/<str:kind>/", content.content_list, name="content"),
    path("content/<str:kind>/new/", content.content_edit, name="content_new"),
    path("content/<str:kind>/<int:pk>/", content.content_edit, name="content_edit"),
    path("content/<str:kind>/<int:pk>/delete/", content.content_delete, name="content_delete"),

    path("reports/", reports.report, name="reports"),
    path("reports/export/<str:what>/", reports.export, name="export"),

    path("line/", line.line_index, name="line"),
    path("line/groups/<int:pk>/save/", line.group_save, name="line_group_save"),
    path("line/groups/<int:pk>/reject/", line.group_reject, name="line_group_reject"),
    path("line/groups/<int:pk>/test/", line.group_test, name="line_group_test"),
    path("line/groups/<int:pk>/refresh/", line.group_refresh, name="line_group_refresh"),
    path("line/notifications/<int:pk>/resend/", line.notification_resend, name="line_resend"),
    path("line/quota/", line.quota_refresh, name="line_quota"),

    path("users/", users.user_list, name="users"),
    path("users/new/", users.user_edit, name="user_new"),
    path("users/<int:pk>/", users.user_edit, name="user_edit"),
    path("users/<int:pk>/2fa-reset/", users.user_otp_reset, name="user_otp_reset"),
]
