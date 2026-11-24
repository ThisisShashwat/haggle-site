from . import catalog


def open_week(request):
    """The competition that is open now, for the sidebar's Ship button; None when no week is open."""
    return {"open_week": catalog.live()}
