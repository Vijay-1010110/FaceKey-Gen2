"""Named MediaPipe Face Landmarker contours.

Each sequence follows the edges in the official FaceLandmarksConnections:
https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/python/vision/face_landmarker.py
The two halves of each lip loop are separated here for visualization. Landmarks
on the right of an unmirrored image correspond to the subject's left.
"""

UPPER_OUTER_LIP = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291)
UPPER_INNER_LIP = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308)
LOWER_INNER_LIP = (78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308)
LOWER_OUTER_LIP = (61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291)
JAW = (234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152,
       377, 400, 378, 379, 365, 397, 288, 361, 323, 454)
CHIN = 152
NOSE = 1
RIGHT_EYE = 33
LEFT_EYE = 263
RIGHT_MOUTH_CORNER = 61
LEFT_MOUTH_CORNER = 291

CONTOURS = {
    "upper_outer_lip": UPPER_OUTER_LIP,
    "upper_inner_lip": UPPER_INNER_LIP,
    "lower_inner_lip": LOWER_INNER_LIP,
    "lower_outer_lip": LOWER_OUTER_LIP,
    "jaw": JAW,
}
REFERENCE_POINTS = (RIGHT_EYE, LEFT_EYE, NOSE, CHIN, RIGHT_MOUTH_CORNER, LEFT_MOUTH_CORNER)

# Sparse unmirrored Face Landmarker sample for expression playback. The JSONL
# metadata records the exact order. Iris centers are optional in older models.
EXPRESSION_POINTS = (33, 263, 133, 362, 159, 145, 386, 374, 70, 105, 107, 300,
                     334, 336, 10, 168, 1, 2, 152, 175, 234, 454, 61, 291,
                     13, 14, 0, 17, 78, 308, 82, 312, 87, 317, 468, 473)
