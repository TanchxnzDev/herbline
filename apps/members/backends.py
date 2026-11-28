"""ล็อกอินสมาชิกด้วย รหัสสมาชิก / เบอร์โทร / อีเมล + รหัสผ่าน"""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

User = get_user_model()


class MemberLoginBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        ident = username.strip()
        digits = re.sub(r"\D", "", ident)
        q = Q(member__code__iexact=ident) | Q(email__iexact=ident)
        if len(digits) >= 9:
            q |= Q(member__phone=digits)
        users = list(User.objects.filter(q, member__isnull=False)[:2])
        if len(users) != 1:
            # ไม่พบ / พบมากกว่า 1 คน: ทำ hash เปล่า ๆ ให้เวลาตอบเท่ากัน (กันเดาว่ามีบัญชีหรือไม่)
            User().set_password(password)
            return None
        user = users[0]
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
