"""Headless Blender mesh exchange. These calls replace bpy's active scene."""

from pathlib import Path

import bpy


def _format(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in (".blend", ".glb"):
        raise ValueError(f"unsupported Blender exchange extension: {path.suffix!r}")
    return suffix


def read_scene(path: Path) -> dict:
    """Read the active scene's base meshes as world-space triangles in metres."""
    if _format(path) == ".glb":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.use_scripts_auto_execute = False
        bpy.ops.import_scene.gltf(filepath=str(path.absolute()))
    else:
        bpy.context.preferences.filepaths.use_scripts_auto_execute = False
        bpy.ops.wm.open_mainfile(filepath=str(path.absolute()), use_scripts=False, load_ui=False)
    bpy.context.view_layer.update()
    source = bpy.context.scene
    units = source.unit_settings
    metres_per_unit = units.scale_length if units.system != "NONE" else 1.0
    objects = []
    for obj in source.objects:
        if obj.type != "MESH":
            continue
        mesh = obj.data
        mesh.calc_loop_triangles()
        transform = obj.matrix_world
        mirrored = transform.to_3x3().determinant() < 0
        objects.append({
            "name": obj.name,
            "vertices": [list((transform @ vertex.co) * metres_per_unit) for vertex in mesh.vertices],
            "faces": [
                list(triangle.vertices)[::-1 if mirrored else 1]
                for triangle in mesh.loop_triangles
            ],
            "color": _object_color(obj),
        })
    return {"objects": objects}


def _object_color(obj) -> list[float]:
    material = next((slot.material for slot in obj.material_slots if slot.material), None)
    if material is None:
        return [0.8, 0.8, 0.8]
    if material.node_tree is not None:
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                color = node.inputs["Base Color"]
                if not color.is_linked:
                    return list(color.default_value[:3])
    return list(material.diffuse_color[:3])


def write_scene(scene: dict, path: Path) -> None:
    """Write separately editable mesh objects from BloodForge scene data."""
    file_format = _format(path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    target = bpy.context.scene
    target.unit_settings.system = "METRIC"
    target.unit_settings.scale_length = 1.0
    for spec in scene["objects"]:
        name = spec["name"]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(spec["vertices"], [], spec["faces"])
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        target.collection.objects.link(obj)

        material = bpy.data.materials.new(f"{name} Material")
        rgba = (*spec["color"], 1.0)
        material.diffuse_color = rgba
        material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = rgba
        mesh.materials.append(material)

    if file_format == ".glb":
        bpy.ops.export_scene.gltf(
            filepath=str(path.absolute()), export_format="GLB", check_existing=False,
            export_yup=True, export_normals=False, export_animations=False,
        )
        return

    preferences = bpy.context.preferences.filepaths
    save_version = preferences.save_version
    try:
        preferences.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(path.absolute()), check_existing=False, copy=True)
    finally:
        preferences.save_version = save_version
