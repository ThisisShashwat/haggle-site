## Description

Every image hides exactly one object. Find it and draw a box around it as `x y width height`, in pixels from the top-left corner.

## Evaluation

Submissions are scored with **mean IoU**: the overlap between your box and the true box, divided by their combined area, averaged over the test set. A perfect box scores 1. A box in the wrong place scores 0.
