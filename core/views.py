from django.shortcuts import render


def home(request):
    # Placeholder until the planner is ported in Phase 3.
    return render(request, "core/home.html")
