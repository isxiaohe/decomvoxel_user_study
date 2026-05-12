import os

DEBUG = True
SECRET_KEY = 'decom-voxel-study-session-key'

curdir = os.path.abspath(os.path.dirname(__file__))

QUESTIONNAIRE_DIR = os.path.join(curdir, 'questionnaires')
QUESTIONNAIRE_SUBMISSIONS_DIR = os.path.join(curdir, 'submissions')

# admin account to check the results and available questionnaires.
QUESTIONNAIRE_BASIC_AUTH = ('decomvoxel', 'decomvoxel')

QUESTIONNAIRE_DEFAULTS = {
    "submit": "Submit",
    "messages": {
        "error": {
            "required": "Field is required"
        },
        "success": "Thank you! Your form has been submitted!"
    }
}

