from django.shortcuts import render
from .models import Apartment

def index(request):
    return render(request, 'pages/dashboard.html', {'active':'dashboard','page_title':'Genel Bakış','apartment_count': Apartment.objects.filter(site=request.site).count(), 'debt_total':'—', 'late_count':'—','paid_count':'—','attention': [], 'activities': []})
