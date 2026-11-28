"""ข้อมูลที่อยู่ประเทศไทย: จังหวัด > อำเภอ/เขต > ตำบล/แขวง (+รหัสไปรษณีย์)"""
from django.db import models


class Province(models.Model):
    name_th = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["name_th"]
        verbose_name = "จังหวัด"
        verbose_name_plural = "จังหวัด"

    def __str__(self) -> str:
        return self.name_th


class District(models.Model):
    province = models.ForeignKey(Province, on_delete=models.CASCADE, related_name="districts")
    name_th = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["name_th"]
        verbose_name = "อำเภอ/เขต"
        verbose_name_plural = "อำเภอ/เขต"

    def __str__(self) -> str:
        return self.name_th


class SubDistrict(models.Model):
    district = models.ForeignKey(District, on_delete=models.CASCADE, related_name="subdistricts")
    name_th = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100, blank=True)
    postcode = models.CharField(max_length=5, blank=True)

    class Meta:
        ordering = ["name_th"]
        verbose_name = "ตำบล/แขวง"
        verbose_name_plural = "ตำบล/แขวง"

    def __str__(self) -> str:
        return self.name_th
