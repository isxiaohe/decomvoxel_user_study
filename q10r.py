from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from functools import wraps
import json
import os
import errno
import random

from flask import abort, Blueprint, render_template, request, Response, session, url_for
from flask import current_app as app


QUESTIONNAIRE_DEFAULTS = {
    "submit": "Submit",
    "messages": {
        "error": {
            "required": "Field is required"
        },
        "success": "Thank you! Your form has been submitted!"
    }
}

SUBMISSION_DATEFMT = '%Y%m%d%H%M%S%f'


q10r = Blueprint('q10r', __name__, template_folder='templates')


def _merge_objects(obj1, obj2):
    """Recursive merge obj2 into obj1. Objects can be dicts and lists."""
    if type(obj1) == list:
        obj1.extend(obj2)
        return obj1
    for k2, v2 in obj2.items():
        v1 = obj1.get(k2)
        if type(v2) == type(v1) in (dict, list):
            _merge_objects(v1, v2)
        else:
            obj1[k2] = v2
    return obj1


def _get_option(opt, val=None):
    opt = 'QUESTIONNAIRE_' + opt
    try:
        val = app.config[opt]
    except KeyError:
        if val is None:
            abort(500, "%s is not configured" % opt)
    return val


def _get_defaults():
    return _merge_objects(deepcopy(QUESTIONNAIRE_DEFAULTS),
                          _get_option('DEFAULTS', {}))


def _post_process_data(data):
    for q in data.get('questions', []):
        # find and index "other" options
        if 'options' in q:
            for i, o in enumerate(q['options']):
                if o.startswith('+'):
                    if 'other_option' in q:
                        abort(500, "only one \"other\" option per question is "
                              "allowed: %s" % o)
                    q['options'][i] = q['other_option'] = o[1:]
    return data


def __get_questionnaire_data(slug):
    """Read questionnaire data from the file pointed by slug."""
    qfile = os.path.join(_get_option('DIR'), slug + '.json')
    try:
        with open(qfile, encoding='utf-8') as f:
            data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError('json top level structure must be object')
    except (TypeError, ValueError, OverflowError) as e:
        app.logger.exception('parse error: %s: %s', qfile, e)
        abort(500, "error in %s" % slug)
    except EnvironmentError as e:
        app.logger.info('I/O error: %s: %s', qfile, e)
        abort(404, "Questionnaire not found: %s" % slug)
    if 'extends' in data:
        data = _merge_objects(__get_questionnaire_data(data['extends']), data)
    else:
        data = _merge_objects(_get_defaults(), data)
    return data


def _get_questionnaire_data(slug):
    return _post_process_data(__get_questionnaire_data(slug))


def _get_submissions(slug):
    sdir = os.path.join(_get_option('SUBMISSIONS_DIR'), slug)
    submissions = {}
    try:
        dirlist = os.listdir(sdir)
    except EnvironmentError as e:
        if e.errno != errno.ENOENT:
            raise
        dirlist = []
    for subm in filter(lambda s: s.endswith('.json'), dirlist):
        with open(os.path.join(sdir, subm), 'r') as f:
            data = json.load(f)
            data = dict(((int(i), [tuple(v) for v in vs]) for i, vs in data.items()))
            dt = datetime.strptime(subm[:-5], SUBMISSION_DATEFMT)
            submissions[dt] = data
    return submissions


def _write_submission(data, slug):
    sdir = os.path.join(_get_option('SUBMISSIONS_DIR'), slug)
    os.makedirs(sdir, exist_ok=True)
    timestamp = datetime.now().strftime(SUBMISSION_DATEFMT)
    sfile = os.path.join(sdir, timestamp + '.json')
    with open(sfile, 'w') as f:
        json.dump(data, f, indent=2)
    print(f'[INFO] write submission {sfile}')


# HTTP Basic Auth
# http://flask.pocoo.org/snippets/8/

def check_auth(username, password):
    """This function is called to check if a username /
    password combination is valid.
    """
    return _get_option('BASIC_AUTH') == (username, password)


def authenticate():
    """Sends a 401 response that enables basic auth"""
    return Response(
    'Could not verify your access level for that URL.\n'
    'You have to login with proper credentials', 401,
    {'WWW-Authenticate': 'Basic realm="Login Required"'})


def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return authenticate()
        return f(*args, **kwargs)
    return decorated


@q10r.route('/')
@requires_auth
def index():
    dir_ = _get_option('DIR')
    qs = map(lambda s: (s[:-5], _get_questionnaire_data(s[:-5])),
             sorted(filter(lambda s: s.endswith('.json'), os.listdir(dir_))))
    return render_template('index.html', questionnaires=qs)


@q10r.route('/<slug>', methods=['GET', 'POST'])
def questionnaire(slug):
    data = _get_questionnaire_data(slug)
    template = data.get('template', 'questionnaire.html')

    if request.method == 'GET':
        return render_template(template, questionnaire=data, slug=slug)
    else:
        submissions = defaultdict(list)
        form = request.form
        for name, values in form.lists():
            if name == 'submit' or name.endswith('.other'):
                continue
            valid = name.startswith('q')
            n = None
            opt = None
            if valid:
                try:
                    rest = name[1:]
                    parts = rest.split('_', 1)
                    n = int(parts[0])
                    if len(parts) > 1:
                        opt = parts[1]
                except ValueError:
                    valid = False
            if not valid:
                app.logger.info('invalid parameter: %s', name)
                return "invalid submission parameters", 400
            if opt is not None:
                # matrix type: q{n}_{opt} format, one value per option
                val = values[0].strip() if values else ''
                submissions[n].append((opt, val, form.get('%s.%s.other' % (name, val))))
            else:
                # other types: q{n} format, multiple values
                submissions[n] = list(filter(any,
                    ((s.strip(), form.get('%s.%s.other' % (name, s.strip())))
                     for s in values)))

        error = False
        errormsgs = data['messages']['error']

        # print(submissions)
        # {0: [('name', None)], 1: [], ...}

        for i, q in enumerate(data['questions']):
            s = submissions.get(i, [])
            required = q.get('required')
            other_opt = q.get('other_option')
            is_matrix = q.get('type') == 'matrix'

            if is_matrix:
                # matrix: [(opt, val, other), ...]
                values = [v[1] for v in s]
                q['matrix_values'] = {v[0]: v[1] for v in s}
            else:
                # other: [(val, other), ...]
                values = list(v[0] for v in s)

            # empty required field error
            empty_required = bool(required) and not any(values)
            # empty "other" field error
            empty_other = (not is_matrix and bool(other_opt)
                           and any(True for v, o in s if v == other_opt and not o))

            if empty_required or empty_other:
                q['error'] = errormsgs['required']
            if values:
                q['value'] = values[0]
                q['values'] = values
            if not is_matrix and other_opt:
                other_vals = list(filter(None, (o for v, o in s if v == other_opt)))
                if other_vals:
                    q['other_value'] = other_vals[0]
            
            error = error or empty_required or empty_other

        if error:
            return render_template(template, questionnaire=data, slug=slug)
        else:
            _write_submission(submissions, slug)
            return render_template("success.html", message=data['messages']['success'])


@q10r.route('/<slug>/results', methods=['GET'])
@requires_auth
def results(slug):
    data = _get_questionnaire_data(slug)
    submissions = _get_submissions(slug)
    return render_template("results.html",
                           questionnaire=data,
                           submissions=submissions)


def _extract_method_mapping(question):
    """Extract method mapping from media sources: label letter -> method name."""
    mapping = {}
    for i, m in enumerate(question.get('media', [])[1:]):  # skip GT (first item)
        label = chr(ord('A') + i)
        source = m.get('source', '')
        parts = source.split('/')
        if len(parts) > 2:
            mapping[label] = parts[2]
    return mapping


ALL_METHODS = {'ours', 'mvsam3d', 'shaper', 'dprecon', 'sam3d', 'simrecon'}


def _rank_to_score(rank, total):
    """Convert rank (1=best) to score uniformly distributed in [1, 5]."""
    if total <= 1:
        return 5.0
    return round(1 + (total - rank) * 4.0 / (total - 1), 2)


@q10r.route('/study', methods=['GET', 'POST'])
def study():
    if request.method == 'GET':
        scene_data = _get_questionnaire_data('user_study')
        object_data = _get_questionnaire_data('object_study')

        scene_qs = scene_data['questions']
        object_qs = object_data['questions']

        n_scene = min(5, len(scene_qs))
        n_objects = min(15, len(object_qs) // 2)  # each object = geo+color pair

        sampled_scene_indices = random.sample(range(len(scene_qs)), n_scene)
        sampled_object_indices = random.sample(range(len(object_qs) // 2), n_objects)

        selection = []
        questions = []
        for idx in sampled_scene_indices:
            selection.append({'source': 'user_study', 'original_index': idx})
            questions.append(deepcopy(scene_qs[idx]))
        for obj_idx in sampled_object_indices:
            geo_idx = obj_idx * 2
            color_idx = obj_idx * 2 + 1
            selection.append({'source': 'object_study', 'original_index': geo_idx})
            questions.append(deepcopy(object_qs[geo_idx]))
            selection.append({'source': 'object_study', 'original_index': color_idx})
            questions.append(deepcopy(object_qs[color_idx]))

        session['study_selection'] = selection

        # Convert to ranking type
        for q in questions:
            q['type'] = 'ranking'
            mm = _extract_method_mapping(q)
            rank_labels = []
            for i, m in enumerate(q['media'][1:]):
                label = q['media_labels'][i + 1]
                if label in mm:
                    rank_labels.append(label)
            q['rank_count'] = len(rank_labels)
            q['rank_labels'] = rank_labels

        combined = {
            'title': '3D Reconstruction Quality Study',
            'comment': [
                'Thank you for participating in this study!',
                'You will evaluate a random subset of reconstruction results.',
                'For each question, the first video/image is Ground Truth. '
                'Rank the methods from 1 (best) to N (worst).'
            ],
            'questions': questions,
            'submit': 'Submit',
            'messages': {
                'error': {'required': 'Field is required'},
                'success': 'Thank you! Your form has been submitted!'
            }
        }

        return render_template('questionnaire.html', questionnaire=combined,
                               slug='study', form_action=url_for('q10r.study'))

    else:  # POST
        selection = session.get('study_selection')
        if not selection:
            abort(400, "Session expired. Please start again.")

        # Reload questions from files
        scene_data = _get_questionnaire_data('user_study')
        object_data = _get_questionnaire_data('object_study')

        questions = []
        for sel in selection:
            if sel['source'] == 'user_study':
                questions.append(deepcopy(
                    scene_data['questions'][sel['original_index']]))
            else:
                questions.append(deepcopy(
                    object_data['questions'][sel['original_index']]))

        # Convert to ranking type (same as GET handler)
        for q in questions:
            q['type'] = 'ranking'
            mm = _extract_method_mapping(q)
            rank_labels = []
            for i, m in enumerate(q['media'][1:]):
                label = q['media_labels'][i + 1]
                if label in mm:
                    rank_labels.append(label)
            q['rank_count'] = len(rank_labels)
            q['rank_labels'] = rank_labels

        # Parse form submissions
        submissions = defaultdict(list)
        form = request.form
        for name, values in form.lists():
            if name == 'submit' or name.endswith('.other'):
                continue
            if not name.startswith('q'):
                continue
            try:
                rest = name[1:]
                parts = rest.split('_', 1)
                n = int(parts[0])
                opt = parts[1] if len(parts) > 1 else None
            except ValueError:
                continue

            if opt is not None:
                val = values[0].strip() if values else ''
                submissions[n].append((opt, val))
            else:
                submissions[n] = [(s.strip(), None) for s in values
                                  if s.strip()]

        # Validate required fields
        error = False

        for i, q in enumerate(questions):
            s = submissions.get(i, [])

            if q.get('type') == 'ranking':
                ranks = {v[0]: int(v[1]) for v in s if v[1]}
                q['rank_values'] = ranks
                rank_count = q.get('rank_count', 0)
                required = q.get('required')

                if required:
                    rv = list(ranks.values())
                    valid = (len(ranks) == rank_count
                             and len(set(rv)) == rank_count
                             and all(1 <= r <= rank_count for r in rv))
                    if not valid:
                        q['error'] = ('Assign a unique rank (1-{}) '
                                      'to each method'.format(rank_count))
                        error = True

            elif q.get('type') == 'matrix':
                values = [v[1] for v in s]
                q['matrix_values'] = {v[0]: v[1] for v in s}
                required = q.get('required')
                if bool(required) and not any(values):
                    q['error'] = 'Field is required'
                    error = True

        if error:
            combined = {
                'title': '3D Reconstruction Quality Study',
                'comment': [
                    'Thank you for participating in this study!',
                    'You will evaluate a random subset of reconstruction results.',
                    'For each question, the first video/image is Ground Truth. '
                    'Rank the methods from 1 (best) to N (worst).'
                ],
                'questions': questions,
                'submit': 'Submit',
                'messages': {
                    'error': {'required': 'Field is required'},
                    'success': 'Thank you! Your form has been submitted!'
                }
            }
            return render_template('questionnaire.html', questionnaire=combined,
                                   slug='study',
                                   form_action=url_for('q10r.study'))

        # Build structured submission
        scene_results = []
        object_results = []

        for i, sel in enumerate(selection):
            q = questions[i]
            method_mapping = _extract_method_mapping(q)
            s = submissions.get(i, [])

            entry = {
                'label': q.get('label', ''),
                'method_mapping': method_mapping,
            }

            if q.get('type') == 'ranking':
                ranks = {v[0]: int(v[1]) for v in s if v[1]}
                rank_count = q.get('rank_count', 0)
                scores = {}
                for label, rank in ranks.items():
                    method = method_mapping.get(label, label)
                    scores[method] = _rank_to_score(rank, rank_count)
                # Missing methods get score 1
                for method in ALL_METHODS:
                    if method not in scores:
                        scores[method] = 1.0
                entry['ranks'] = {method_mapping.get(l, l): r
                                 for l, r in ranks.items()}
                entry['scores'] = scores
            else:
                entry['answers'] = {v[0]: v[1] for v in s}

            if sel['source'] == 'user_study':
                scene_results.append(entry)
            else:
                object_results.append(entry)

        submission_data = {
            'scene_questions': scene_results,
            'object_questions': object_results
        }

        _write_submission(submission_data, 'study')
        session.pop('study_selection', None)

        return render_template("success.html",
                               message="Thank you! Your form has been submitted!")


@q10r.route('/study/results')
@requires_auth
def study_results():
    sdir = os.path.join(_get_option('SUBMISSIONS_DIR'), 'study')
    submissions = []
    try:
        files = sorted(os.listdir(sdir))
    except EnvironmentError:
        files = []
    for fname in files:
        if not fname.endswith('.json'):
            continue
        with open(os.path.join(sdir, fname)) as f:
            data = json.load(f)
        dt = datetime.strptime(fname[:-5], SUBMISSION_DATEFMT)
        submissions.append((dt, data))

    # Aggregate scores by actual method name
    scene_agg = defaultdict(lambda: defaultdict(list))
    object_geo_agg = defaultdict(lambda: defaultdict(list))
    object_color_agg = defaultdict(lambda: defaultdict(list))

    for dt, data in submissions:
        for q in data.get('scene_questions', []):
            mapping = q.get('method_mapping', {})
            if 'scores' in q:
                for method, score in q['scores'].items():
                    scene_agg[method]['rating'].append(float(score))
            else:
                for label, score in q.get('answers', {}).items():
                    method = mapping.get(label, label)
                    scene_agg[method]['rating'].append(float(score))

        for q in data.get('object_questions', []):
            mapping = q.get('method_mapping', {})
            is_geo = q.get('label', '').startswith('geo')
            agg = object_geo_agg if is_geo else object_color_agg
            if 'scores' in q:
                for method, score in q['scores'].items():
                    agg[method]['rating'].append(float(score))
            else:
                for opt, score in q.get('answers', {}).items():
                    parts = opt.split(' ', 1)
                    letter = parts[0]
                    metric = parts[1] if len(parts) > 1 else opt
                    method = mapping.get(letter, letter)
                    agg[method][metric].append(float(score))

    def _avg(agg):
        result = {}
        for method, metrics in agg.items():
            result[method] = {}
            for metric, scores in metrics.items():
                result[method][metric] = {
                    'mean': round(sum(scores) / len(scores), 2),
                    'count': len(scores)
                }
        return result

    return render_template('study_results.html',
                          submissions=submissions,
                          scene_stats=_avg(scene_agg),
                          object_geo_stats=_avg(object_geo_agg),
                          object_color_stats=_avg(object_color_agg))
