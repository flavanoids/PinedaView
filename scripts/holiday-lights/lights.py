# SPDX-License-Identifier: Apache-2.0
"""Path trace one string of lights round the clock's edge, in Blender.

    blender -b -P lights.py -- <c9|fairy|garland> <bulbs|wall> <out.exr> <samples>

``bulbs`` is what the camera sees of the string, on nothing; ``wall`` is the
light it throws on a white wall behind it, the string itself hidden. Bulbs in
the same light group stand far enough apart that each one's light, on its
neighbours and the wire too, can be cut out on its own, then coloured and
dimmed without rendering again (strips.py). Where they are goes beside the
picture, as ``<out>.json``. One unit is 100 px.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

KIND, LAYER, OUT, SAMPLES = sys.argv[sys.argv.index("--") + 1 :][:4]
W, H = 20.48, 12.8
GROUPS = 8
BULBS: list[dict] = []
MARGIN = 0.20
SAG = 0.10 if KIND == "c9" else 0.07
CORNERS = [(MARGIN, H - MARGIN), (W - MARGIN, H - MARGIN), (W - MARGIN, MARGIN), (MARGIN, MARGIN)]
rand = random.Random(7).uniform
pick = random.Random(8).choice


# -- the scene -------------------------------------------------------------


def set_up() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("HIP", "OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == backend for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            break
    c = scene.cycles
    c.samples = int(SAMPLES)
    c.use_denoising = True
    c.max_bounces = 10
    c.transparent_max_bounces = 12
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 4
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = 2048, 1280, 100
    r.film_transparent = True
    for name in (*(f"g{i}" for i in range(GROUPS)), "studio"):
        scene.view_layers[0].lightgroups.add(name=name)
    camera = bpy.data.cameras.new("camera")
    camera.type = "ORTHO"
    camera.ortho_scale = W
    scene.camera = bpy.data.objects.new("camera", camera)
    scene.camera.location = (W / 2, H / 2, 12)
    scene.collection.objects.link(scene.camera)
    return scene


def studio(scene: bpy.types.Scene) -> None:
    """Two soft boxes, for the highlights on the glass and the fir."""
    power = 2.2 if KIND == "garland" else 1.0
    for at, energy, size in (((W * 0.3, H * 1.1, 7), 420, 5), ((W * 0.9, H * 0.2, 8), 130, 4)):
        light = bpy.data.lights.new("softbox", "AREA")
        light.energy = energy * power
        light.size = size
        obj = bpy.data.objects.new("softbox", light)
        obj.location = at
        obj.rotation_euler = (
            (Vector((W / 2, H / 2, 0)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
        )
        obj.lightgroup = "studio"
        scene.collection.objects.link(obj)


# -- materials -------------------------------------------------------------


def material(name: str, build) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(build(tree), out.inputs[0])
    return mat


def principled(tree, **inputs):
    node = tree.nodes.new("ShaderNodeBsdfPrincipled")
    for name, value in inputs.items():
        node.inputs[name.replace("_", " ")].default_value = value
    return node


def solid(colour, rough: float, **more) -> bpy.types.Material:
    return material(
        "solid",
        lambda t: principled(t, Base_Color=(*colour, 1), Roughness=rough, **more).outputs[0],
    )


def emitter(colour, strength: float) -> bpy.types.Material:
    def build(tree):
        node = tree.nodes.new("ShaderNodeEmission")
        node.inputs[0].default_value = (*colour, 1)
        node.inputs[1].default_value = strength
        return node.outputs[0]

    return material("filament", build)


def glass(colour) -> bpy.types.Material:
    """Coloured glass to look at, but only a filter to the light passing out:
    tracing that as refraction would be all noise."""

    def build(tree):
        seen = principled(
            tree,
            Base_Color=(*colour, 1),
            Roughness=0.06,
            IOR=1.3,
            Transmission_Weight=1.0,
            Coat_Weight=1.0,
            Coat_Roughness=0.03,
        )
        filtered = tree.nodes.new("ShaderNodeBsdfTransparent")
        filtered.inputs[0].default_value = (*[0.25 + 0.75 * c for c in colour], 1)
        path = tree.nodes.new("ShaderNodeLightPath")
        either = tree.nodes.new("ShaderNodeMath")
        either.operation = "MAXIMUM"
        mix = tree.nodes.new("ShaderNodeMixShader")
        tree.links.new(path.outputs["Is Shadow Ray"], either.inputs[0])
        tree.links.new(path.outputs["Is Diffuse Ray"], either.inputs[1])
        tree.links.new(either.outputs[0], mix.inputs[0])
        tree.links.new(seen.outputs[0], mix.inputs[1])
        tree.links.new(filtered.outputs[0], mix.inputs[2])
        return mix.outputs[0]

    return material("glass", build)


# -- shapes ----------------------------------------------------------------


def lathe(name: str, profile, sides: int = 32) -> bpy.types.Mesh:
    """A mesh turned from (height, radius) pairs."""
    turn = [2 * math.pi * i / sides for i in range(sides)]
    verts = [(r * math.cos(a), r * math.sin(a), z) for z, r in profile for a in turn]
    faces = [
        (
            j * sides + i,
            j * sides + (i + 1) % sides,
            (j + 1) * sides + (i + 1) % sides,
            (j + 1) * sides + i,
        )
        for j in range(len(profile) - 1)
        for i in range(sides)
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.shade_smooth()
    mesh.materials.append(None)
    return mesh


def bulb_profile(length: float, radius: float):
    """The old C9 shape: full a third of the way up, then drawn to a point."""
    out = []
    for i in range(41):
        t = i / 40
        if t > 0.34:
            r = (1 - ((t - 0.34) / 0.66) ** 2) ** 0.62
        else:
            r = 0.55 + 0.45 * math.sin(t / 0.34 * math.pi / 2)
        out.append((t * length, max(r * radius, 0.0005)))
    return out


def standing(at: Vector, up: Vector) -> Matrix:
    """Where a mesh goes to stand at `at` with its own z along `up`."""
    z = up.normalized()
    x = z.cross(Vector((0, 0, 1)))
    x = x.normalized() if x.length > 1e-6 else Vector((1, 0, 0))
    m = Matrix((x, z.cross(x), z)).transposed().to_4x4()
    m.translation = at
    return m


def put(mesh, mat, where: Matrix, group: str | None = None) -> None:
    obj = bpy.data.objects.new(mesh.name, mesh)
    obj.matrix_world = where
    bpy.context.scene.collection.objects.link(obj)
    obj.material_slots[0].link = "OBJECT"
    obj.material_slots[0].material = mat
    if group:
        obj.lightgroup = group
    obj.visible_camera = LAYER == "bulbs"


def light(core, mat, where: Matrix, reach: float, hue: int) -> None:
    """Light the next bulb: its filament, in its group, and where its middle is."""
    group = len(BULBS) % GROUPS
    put(core, mat, where, f"g{group}")
    middle = where @ Vector((0, 0, reach))
    BULBS.append({"x": middle.x * 100, "y": (H - middle.y) * 100, "group": group, "hue": hue})


# -- the wire --------------------------------------------------------------


def wire_path() -> list[tuple[Vector, Vector]]:
    """Points round the edge, sagging between its clips, each with the way in."""
    points = []
    ways = [Vector((0, -1, 0)), Vector((-1, 0, 0)), Vector((0, 1, 0)), Vector((1, 0, 0))]
    for i, (way, clips) in enumerate(zip(ways, (8, 5, 8, 5), strict=True)):
        a = Vector((*CORNERS[i], 0))
        b = Vector((*CORNERS[(i + 1) % 4], 0))
        for k in range(clips * 8):
            dip = math.sin(math.pi * (k / 8 % 1))
            wobble = rand(-0.008, 0.008)
            points.append(
                (
                    a.lerp(b, k / (clips * 8))
                    + way * (dip * SAG + wobble)
                    + Vector((0, 0, 0.16 + 0.04 * dip)),
                    way,
                )
            )
    return points


def along(path, spacing: float) -> list[tuple[Vector, Vector]]:
    """Evenly spaced places on the path, in a multiple of GROUPS."""
    ends = [path[(i + 1) % len(path)][0] for i in range(len(path))]
    reach = [0.0]
    for (p, _), q in zip(path, ends, strict=True):
        reach.append(reach[-1] + (q - p).length)
    n = round(reach[-1] / spacing / GROUPS) * GROUPS
    out, j = [], 0
    for k in range(n):
        d = (k + 0.5) * reach[-1] / n
        while reach[j + 1] < d:
            j += 1
        out.append(
            (path[j][0].lerp(ends[j], (d - reach[j]) / (reach[j + 1] - reach[j])), path[j][1])
        )
    return out


def cable(points, radius: float, mat) -> None:
    curve = bpy.data.curves.new("wire", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    line.use_cyclic_u = True
    for q, p in zip(line.points, points, strict=True):
        q.co = (*p, 1)
    curve.materials.append(mat)
    obj = bpy.data.objects.new("wire", curve)
    obj.visible_camera = LAYER == "bulbs"
    bpy.context.scene.collection.objects.link(obj)


# -- the strings -----------------------------------------------------------


def big_bulbs(path, green) -> None:
    colours = [(0.95, 0.018, 0.02), (0.015, 0.62, 0.06), (1, 0.40, 0.02), (0.03, 0.13, 0.95)]
    lit = [(1, 0.10, 0.06), (0.16, 1, 0.22), (1, 0.55, 0.13), (0.16, 0.34, 1)]
    power = [27, 21, 21, 32]
    shape = bulb_profile(0.66, 0.165)
    shell = lathe("shell", shape)
    core = lathe("core", [(z * 0.62 + 0.07, r * 0.42) for z, r in shape])
    socket = lathe(
        "socket",
        [(-0.17, 0), (-0.17, 0.07), (-0.16, 0.085), (-0.02, 0.10), (0.02, 0.105), (0.03, 0.09)],
    )
    shells = [glass(c) for c in colours]
    cores = [emitter(c, p) for c, p in zip(lit, power, strict=True)]

    # Clear of the corners, where the two sides' bulbs would cross; one bulb
    # out of each corner on the diagonal instead.
    corners = [Vector((x, y, 0.17)) for x, y in CORNERS]
    ring = []
    for spot in along(path, 1.16):
        if min((spot[0].xy - c.xy).length for c in corners) <= 1.0:
            continue
        if ring and ring[-1][1] != spot[1]:
            way = (ring[-1][1] + spot[1]).normalized()
            near = min(corners, key=lambda c: (ring[-1][0] - c).length + (spot[0] - c).length)
            ring.append((near, way))
        ring.append(spot)
    ring.append((corners[0], Vector((1, -1, 0)).normalized()))

    for i, (at, way) in enumerate(ring):
        lean = way + Vector((rand(-0.28, 0.28), rand(-0.28, 0.28), rand(0, 0.18)))
        where = standing(at + way * 0.10 + Vector((0, 0, 0.14)), lean)
        put(socket, green, where)
        put(shell, shells[i % 4], where)
        light(core, cores[i % 4], where, 0.3, i % 4)


def small_bulbs(path, green) -> None:
    fir = KIND == "garland"
    shape = bulb_profile(0.21, 0.05)
    shell = lathe("shell", shape, 20)
    core = lathe("core", [(z * 0.7 + 0.02, r * 0.5) for z, r in shape], 12)
    socket = lathe("socket", [(-0.12, 0), (-0.12, 0.035), (0.02, 0.045), (0.03, 0.03)], 16)
    clear = glass((0.96, 0.96, 0.96))
    glow = emitter((1, 1, 1), 60 if fir else 42)
    for i, (at, way) in enumerate(along(path, 0.78 if fir else 0.62)):
        spot = at + way * rand(-0.05, 0.38) + Vector((0, 0, rand(0.22, 0.38))) if fir else at
        lean = way * rand(-0.2, 1) + Vector((rand(-0.9, 0.9), rand(-0.9, 0.9), rand(0, 0.7)))
        where = standing(spot + lean.normalized() * 0.05, lean)
        put(socket, green, where)
        put(shell, clear, where)
        light(core, glow, where, 0.1, (i * 7 + i // 5) % 4)


def sprig(needles: int, length: float) -> bpy.types.Mesh:
    verts, faces = [], []

    def spike(a: Vector, b: Vector, radius: float) -> None:
        z = (b - a).normalized()
        x = z.orthogonal().normalized()
        y = z.cross(x)
        k = len(verts)
        for end, r in ((a, radius), (b, radius * 0.45)):
            verts.extend(
                end + (x * math.cos(q * 2.094) + y * math.sin(q * 2.094)) * r for q in range(3)
            )
        faces.extend((k + q, k + (q + 1) % 3, k + 3 + (q + 1) % 3, k + 3 + q) for q in range(3))

    spike(Vector((0, 0, 0)), Vector((0, 0, length)), 0.012)
    for i in range(needles):
        t = i / needles
        turn = i * 2.399  # the golden angle, as needles grow
        reach = 0.19 * (1 - 0.45 * t)
        foot = Vector((0, 0, length * (0.06 + 0.94 * t)))
        spike(
            foot, foot + Vector((math.cos(turn) * 0.8, math.sin(turn) * 0.8, 0.75)) * reach, 0.0125
        )
    mesh = bpy.data.meshes.new("sprig")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(None)
    return mesh


def fir(path) -> None:
    sprigs = [sprig(110, 0.52), sprig(90, 0.44), sprig(120, 0.6)]
    greens = [
        solid((0.03, 0.15, 0.055), 0.42),
        solid((0.05, 0.21, 0.07), 0.45),
        solid((0.07, 0.24, 0.12), 0.45),
    ]
    for at, way in along(path, 0.024):
        run = Vector((-way.y, way.x, 0)) * pick((1, 1, 1, -1))
        lean = run * rand(0.4, 1) + way * rand(-0.5, 1.0) + Vector((0, 0, rand(-0.1, 0.55)))
        foot = at + way * rand(-0.16, 0.22) + Vector((0, 0, rand(-0.08, 0.14)))
        put(pick(sprigs), pick(greens), standing(foot, lean))
    berry = lathe(
        "berry",
        [
            (
                0.075 * (1 - math.cos(math.pi * i / 12)),
                max(0.0005, 0.075 * math.sin(math.pi * i / 12)),
            )
            for i in range(13)
        ],
        20,
    )
    red = solid((0.55, 0.008, 0.012), 0.12, Coat_Weight=1.0)
    for at, way in along(path, 1.9):
        for _ in range(3):
            spot = (
                at + way * rand(0.05, 0.26) + Vector((rand(-0.13, 0.13), rand(-0.13, 0.13), 0.34))
            )
            put(berry, red, standing(spot, Vector((0, 0, 1))))


def main() -> None:
    scene = set_up()
    green = solid((0.008, 0.045, 0.018), 0.35)
    path = wire_path()
    cable([p for p, _ in path], 0.022, green)
    if KIND != "garland":
        twist = [
            p + Vector((math.sin(i * 0.9) * 0.028, math.cos(i * 0.9) * 0.028, 0.03))
            for i, (p, _) in enumerate(path)
        ]
        cable(twist, 0.018, green)
    if KIND == "c9":
        big_bulbs(path, green)
    else:
        small_bulbs(path, green)
    if KIND == "garland":
        fir(path)
    if LAYER == "wall":
        mesh = bpy.data.meshes.new("wall")
        mesh.from_pydata(
            [(-3, -3, 0), (W + 3, -3, 0), (W + 3, H + 3, 0), (-3, H + 3, 0)], [], [(0, 1, 2, 3)]
        )
        mesh.materials.append(solid((0.8, 0.8, 0.8), 1.0, Specular_IOR_Level=0.0))
        scene.collection.objects.link(bpy.data.objects.new("wall", mesh))
    studio(scene)
    image = scene.render.image_settings
    image.media_type = "MULTI_LAYER_IMAGE"
    image.file_format = "OPEN_EXR_MULTILAYER"
    image.color_depth = "16"
    scene.render.filepath = OUT
    bpy.ops.render.render(write_still=True)
    Path(f"{OUT}.json").write_text(json.dumps(BULBS))


main()
