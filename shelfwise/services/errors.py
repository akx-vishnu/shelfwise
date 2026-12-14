class ShelfwiseError(Exception):
    """A problem whose message is safe and useful to show to the person using the app."""


class NotAllowed(ShelfwiseError):
    """The signed-in user's role does not permit this action."""
