from django.urls import path
from pages import authentication, dashboard, residents, debts, payments, expenses, vehicles, reports, settings_page, history, documents, resident_columns

urlpatterns = [
    path("giris/", authentication.SignIn.as_view(), name="login"),
    path("cikis/", authentication.SignOut.as_view(), name="logout"),
    path("apartman-sec/", authentication.switch_site, name="switch_site"),
    path("", dashboard.index, name="dashboard"),
    path("daireler/", residents.index, name="residents"),
    path("daireler/ozellikler/", resident_columns.configure, name="resident_columns"),
    path("daireler/yeni/", residents.create, name="resident_create"),
    path("daireler/<int:number>/ata/", residents.assign, name="resident_assign"),
    path("daireler/<int:number>/bitir/<int:occupancy_id>/", residents.end, name="resident_end"),
    path("daireler/<int:number>/oturum/", residents.occupancy_status, name="resident_occupancy"),
    path("daireler/<int:number>/", residents.detail, name="resident_detail"),
    path("daireler/<int:number>/duzenle/", residents.edit, name="resident_edit"),
    path("borclar/", debts.index, name="debts"),
    path("odemeler/", payments.index, name="payments"),
    path("giderler/", expenses.index, name="expenses"),
    path("araclar/", vehicles.index, name="vehicles"),
    path("raporlar/", reports.index, name="reports"),
    path("daireler/<int:number>/gecmis/<str:kind>/<int:record_id>/", history.correct, name="history_correct"),
    path("daireler/<int:number>/belge-ekle/", documents.add, name="document_add"),
    path("daireler/<int:number>/belge/<int:document_id>/", documents.download, name="document_download"),
    path("ayarlar/gecmis/", settings_page.history_settings, name="history_settings"),
    path("ayarlar/", settings_page.index, name="settings"),
]
