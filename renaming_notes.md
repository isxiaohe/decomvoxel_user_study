# Method Folder Renaming Notes

## Goal
Rename all method folders under `renders/` to match GT naming: `obj_{gt_index}_colored`

## Two categories of methods

### 1. dprecon — order already consistent with GT
- **dprecon**: folder `color_mesh_eXXX_{seq}` -> seq maps directly to GT's sequential order -> `obj_{gt_index}_colored`

### 2. sam3d, shaper, ours, mvsam3d, simrecon — need mapping
- **simrecon**: folder `obj_{instance_id}` -> for **replica** need idx_to_instance_id_mappings reverse lookup; for **scannetpp** instance_id matches GT directly, just add `_colored`
1. Use `method_idx_to_instance_id_mappings/{method}/{dataset}/{scan}/mapping.json`:
   - From folder name (glb_name), get `mask` field = instance_id
2. Use `idx_to_instance_id_mappings/{dataset}_scan{N}_idx_to_instance_id.json`:
   - Reverse lookup: instance_id -> idx (0-based key)
   - **GT mesh name is 1-based**: `gt_index = idx + 1`
   - Result: `obj_{gt_index}_colored`

## Directory structure
```
renders/
  gt/{dataset}/{scan}/obj_{id}_colored/{color,geo}.mp4
  {method}/{dataset}/{scan}/{method_naming}/{color,geo}.mp4

idx_to_instance_id_mappings/{dataset}_scan{N}_idx_to_instance_id.json
method_idx_to_instance_id_mappings/{method}/{dataset}/{scan}/mapping.json
```

## Method naming patterns
| Method | Folder format | Example |
|--------|--------------|---------|
| sam3d | `{id}-a-{category}` / `{id}-{cls}` | `035-a-monitor` |
| shaper | `obj{seq:03d}_mesh` | `obj000_mesh` |
| ours | `geometry_{seq}` | `geometry_0` |
| mvsam3d | `result_merged_scene_inverse[.glb_{seq}]` | `result_merged_scene_inverse.glb_1` |
| dprecon | `color_mesh_eXXX_{seq}` | `color_mesh_e754_1` |
| simrecon | `obj_{instance_id}` | `obj_11` |
