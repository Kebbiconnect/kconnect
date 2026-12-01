from django.conf import settings
from .access import active, editor

def editorial_navigation(request):
    user=request.user
    return {'editorial_available':bool(settings.KPN_EDITORIAL_ENABLED and active(user) and (editor(user) or user.role in {'LGA','ZONAL'})),'editorial_auto_publish':bool(getattr(settings,'KPN_EDITORIAL_AUTO_PUBLISH',False)),
            # §31: the Community Voice management pages are editor-only;
            # the nav link shows exactly to the users the pages accept.
            'voice_tools_available':bool(settings.KPN_EDITORIAL_ENABLED and active(user) and editor(user))}
