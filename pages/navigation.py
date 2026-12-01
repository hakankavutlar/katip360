MENU = [
    {"key": "dashboard", "label": "Genel Bakış", "url": "/", "icon": "home"},
    {"key": "residents", "label": "Daire Sakinleri", "url": "/daireler/", "icon": "users"},
    {"key": "debts", "label": "Borçlar", "url": "/borclar/", "icon": "wallet"},
    {"key": "payments", "label": "Ödemeler", "url": "/odemeler/", "icon": "payment"},
    {"key": "statements", "label": "Hesap Ekstreleri", "url": "/ekstreler/", "icon": "receipt"},
    {"key": "expenses", "label": "Giderler", "url": "/giderler/", "icon": "receipt"},
    {"key": "treasury", "label": "Kasa ve Banka", "url": "/kasa/", "icon": "wallet"},
    {"key": "vehicles", "label": "Araçlar", "url": "/araclar/", "icon": "car"},
    {"key": "reports", "label": "Raporlar", "url": "/raporlar/", "icon": "chart"},
    {"key": "settings", "label": "Ayarlar", "url": "/ayarlar/", "icon": "settings"},
]

def menu(request):
    return {"menu_items": MENU, "active_site": getattr(request, "site", None), "memberships": getattr(request, "memberships", []), "can_edit": getattr(getattr(request, "membership", None), "role", None) == "manager", "membership": getattr(request, "membership", None)}
