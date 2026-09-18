"""Where to pick a conversation up from.

Its own file because it is small, easy to get subtly wrong, and expensive when
it is: too far forward and messages are skipped for good, with nothing to show
they are missing.

The rule: **the files on disk are the truth, and the checkpoint may only
agree with them.** The checkpoint is a shortcut for not re-reading ground
already covered. It is never permission to skip ground that was never covered.

That matters because the two can disagree in both directions.

  * The checkpoint can be LOST or corrupted, leaving the files ahead of it.
    Fine: start from what the files prove and re-read a little.
  * The checkpoint can be AHEAD, because it was written when a batch was
    meant to land and the write then failed. Following it would skip
    everything in that gap, permanently and silently. So it is not followed.

A checkpoint with nothing on disk behind it is not trusted at all -- that is
the shape of an archive that was moved or deleted while its checkpoint stayed
behind, and starting over is right there.
"""


def resume_point(checkpoint_id, highest_on_disk):
    """The message id to read after. Never past what the files can prove."""
    try:
        checkpoint_id = int(checkpoint_id or 0)
    except (TypeError, ValueError):
        checkpoint_id = 0
    try:
        highest_on_disk = int(highest_on_disk or 0)
    except (TypeError, ValueError):
        highest_on_disk = 0
    if highest_on_disk <= 0:
        # Nothing archived. Whatever the checkpoint claims, there is nothing
        # behind it, so start at the beginning.
        return 0
    if checkpoint_id <= 0:
        return highest_on_disk
    return min(checkpoint_id, highest_on_disk)
