from django.contrib.auth import get_user_model
U=get_user_model()
qs=U.objects.filter(email='prefect@perpl.online')
print('COUNT',qs.count())
print(qs.delete())
print('ALL',U.objects.count())
