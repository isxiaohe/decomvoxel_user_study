import json, os, random

random.seed(42)

RENDERS = "/Users/matthew-xh/Study/CS/projects/decom-voxel/q10r/static/renders"
METHODS = ["sam3d", "mvsam3d", "shaper", "ours", "dprecon", "simrecon"]
GEO_LABELS = ["A", "B", "C", "D", "E", "F"]
COLOR_LABELS = ["A", "B", "C", "D", "E"]  # no shaper

GT_SCENES = {
    "replica": ["scan1","scan2","scan3","scan4","scan5","scan6","scan7","scan8"],
    "scannetpp": ["scan1","scan2","scan3","scan6","scan7","scan8"]
}

# Per-scene shuffled mapping
scene_mapping = {}
for dataset in ["replica", "scannetpp"]:
    for scan in GT_SCENES[dataset]:
        shuffled = METHODS.copy()
        random.shuffle(shuffled)
        scene_mapping[f"{dataset}/{scan}"] = dict(zip(GEO_LABELS, shuffled))

questions = []
obj_count = 0
detail_mapping = {}

for dataset in ["replica", "scannetpp"]:
    for scan in GT_SCENES[dataset]:
        gt_scan_dir = os.path.join(RENDERS, "gt", dataset, scan)
        if not os.path.isdir(gt_scan_dir):
            continue
        gt_objects = sorted([d for d in os.listdir(gt_scan_dir)
                           if os.path.isdir(os.path.join(gt_scan_dir, d)) and not d.startswith('.')])

        mapping = scene_mapping[f"{dataset}/{scan}"]

        for obj_name in gt_objects:
            gt_obj_dir = os.path.join(gt_scan_dir, obj_name)
            gt_geo = os.path.join(gt_obj_dir, "geo.mp4")
            gt_color = os.path.join(gt_obj_dir, "color.mp4")
            if not os.path.exists(gt_geo) or not os.path.exists(gt_color):
                continue

            available_geo = {}
            available_color = {}
            for label, method in mapping.items():
                method_obj_dir = os.path.join(RENDERS, method, dataset, scan, obj_name)
                if os.path.isdir(method_obj_dir):
                    if os.path.exists(os.path.join(method_obj_dir, "geo.mp4")):
                        available_geo[label] = method
                    if method != "shaper" and os.path.exists(os.path.join(method_obj_dir, "color.mp4")):
                        available_color[label] = method

            obj_count += 1
            detail_mapping[f"{dataset}/{scan}/{obj_name}"] = {
                "geo": available_geo,
                "color": available_color
            }

            # Geo question
            media = [{"type": "video", "source": f"static/renders/gt/{dataset}/{scan}/{obj_name}/geo.mp4"}]
            media_labels = ["Ground Truth"]
            options = []
            for label in GEO_LABELS:
                media_labels.append(label)
                if label in available_geo:
                    method = available_geo[label]
                    media.append({"type": "video",
                                 "source": f"static/renders/{method}/{dataset}/{scan}/{obj_name}/geo.mp4"})
                    options.extend([f"{label} 完整合理", f"{label} 与GT一致"])
                else:
                    media.append({"type": "placeholder"})

            questions.append({
                "type": "matrix",
                "label": f"geo #{obj_count} ({dataset}/{scan}/{obj_name})",
                "media": media,
                "media_labels": media_labels,
                "help": "第一个视频为GT。评价每个方法的几何重建：完整合理程度、与GT一致程度。",
                "required": True,
                "options": options,
                "min": 1, "max": 5, "step": 1
            })

            # Color question (shaper excluded, relabel A-E)
            color_label_map = {}
            ci = 0
            for label in GEO_LABELS:
                if mapping[label] != "shaper":
                    color_label_map[COLOR_LABELS[ci]] = label
                    ci += 1

            media = [{"type": "video", "source": f"static/renders/gt/{dataset}/{scan}/{obj_name}/color.mp4"}]
            media_labels = ["Ground Truth"]
            options = []
            for clabel, glabel in color_label_map.items():
                method = mapping[glabel]
                media_labels.append(clabel)
                if glabel in available_color:
                    media.append({"type": "video",
                                 "source": f"static/renders/{method}/{dataset}/{scan}/{obj_name}/color.mp4"})
                    options.extend([f"{clabel} 完整合理", f"{clabel} 与GT一致"])
                else:
                    media.append({"type": "placeholder"})

            questions.append({
                "type": "matrix",
                "label": f"color #{obj_count} ({dataset}/{scan}/{obj_name})",
                "media": media,
                "media_labels": media_labels,
                "help": "第一个视频为GT。评价每个方法的外观重建：完整合理程度、与GT一致程度。",
                "required": True,
                "options": options,
                "min": 1, "max": 5, "step": 1
            })

with open(os.path.join(RENDERS, "object_study_mapping.json"), 'w') as f:
    json.dump(detail_mapping, f, indent=2, ensure_ascii=False)

questionnaire = {
    "title": "Object-level Reconstruction Quality Assessment",
    "comment": [
        "评价每个方法对单个物体的重建质量。",
        "每个题目第一个视频为Ground Truth（参考），后续为各方法结果（A-F随机匿名，缺失方法显示为占位符）。",
        "geo题目评价几何重建，color题目评价外观重建。",
        "每个方法需要评价两个指标：完整合理程度（1=很差，5=很好）和与GT一致程度（1=完全不一致，5=完全一致）。",
        "shaper不参与color评价。"
    ],
    "questions": questions
}

with open("/Users/matthew-xh/Study/CS/projects/decom-voxel/q10r/questionnaires/object_study.json", 'w') as f:
    json.dump(questionnaire, f, indent=2, ensure_ascii=False)

geo_count = sum(1 for q in questions if q['label'].startswith('geo'))
color_count = sum(1 for q in questions if q['label'].startswith('color'))
print(f"Total objects: {obj_count}")
print(f"Total questions: {len(questions)} (geo: {geo_count}, color: {color_count})")
