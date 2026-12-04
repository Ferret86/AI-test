"""Procedural rainy alley in Blender (bpy) - rendered in 8 build-up stages.

Usage:  python3 build_alley.py <stage 1-8> <out.png> [res_x] [samples]
No downloaded models or textures: every shape, material and light is code.
"""
import sys, math, random
import bpy, bmesh
from mathutils import Vector

STAGE = int(sys.argv[1]) if len(sys.argv) > 1 else 8
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/alley.png"
RES_X = int(sys.argv[3]) if len(sys.argv) > 3 else 540
SAMPLES = int(sys.argv[4]) if len(sys.argv) > 4 else 64

CLAY = STAGE == 1          # 1 model: grey clay
TEX = STAGE >= 3           # 3 texture: dirt, cracks, stains
SHADE = STAGE >= 4         # 4 shading: wet / shiny / dull
NIGHT = STAGE >= 5         # 5 lighting: street lamp + blue window
FOG = STAGE >= 6           # 6 fog
RAIN = STAGE >= 7          # 7 rain
# 8 = post-processing (done in post.py)

random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
col = scene.collection

W = 2.5        # half alley width
END = 20.0     # far building
H = 14.0       # wall height

# ---------------------------------------------------------------- materials
def _nodes(mat):
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return nt, bsdf, out

def _noise(nt, scale, detail=6, rough=0.6):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    return n

def _ramp(nt, src, a, b, ca=(0, 0, 0, 1), cb=(1, 1, 1, 1)):
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.color_ramp.elements[0].position = a
    r.color_ramp.elements[0].color = ca
    r.color_ramp.elements[1].position = b
    r.color_ramp.elements[1].color = cb
    nt.links.new(src, r.inputs["Fac"])
    return r

def _mix(nt, fac, c1, c2, blend="MIX"):
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend
    for sock, v in ((0, fac), (6, c1), (7, c2)):
        if isinstance(v, (int, float)):
            m.inputs[sock].default_value = v
        elif isinstance(v, tuple):
            m.inputs[sock].default_value = v
        else:
            nt.links.new(v, m.inputs[sock])
    return m.outputs[2]

def _world_pos_2d(nt, axis):
    """World position projected on the wall plane (for brick textures)."""
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    u = "Y" if axis == "x" else "X"
    nt.links.new(sep.outputs[u], comb.inputs["X"])
    nt.links.new(sep.outputs["Z"], comb.inputs["Y"])
    return comb.outputs[0], sep

def make_mat(name, color, rough=0.6, metal=0.0, kind=None, axis="x",
             emit=None, emit_strength=0.0, grime=0.5):
    mat = bpy.data.materials.new(name)
    nt, bsdf, out = _nodes(mat)
    base = (*color, 1.0)
    if CLAY:
        base, rough, metal = (0.62, 0.62, 0.62, 1), 0.7, 0.0
    if not SHADE and not CLAY:
        rough, metal = 0.85, 0.0           # everything dull before "shading"
    col_out = None
    rough_out = None
    normal_out = None

    if kind == "brick":
        vec, sep = _world_pos_2d(nt, axis)
        b = nt.nodes.new("ShaderNodeTexBrick")
        nt.links.new(vec, b.inputs["Vector"])
        b.inputs["Scale"].default_value = 4.0
        b.inputs["Mortar Size"].default_value = 0.012
        b.inputs["Row Height"].default_value = 0.3
        b.offset_frequency = 2
        c1 = tuple(min(1, c * 1.15) for c in base[:3]) + (1,)
        c2 = tuple(c * 0.7 for c in base[:3]) + (1,)
        b.inputs["Color1"].default_value = c1 if TEX else base
        b.inputs["Color2"].default_value = c2 if TEX else base
        mortar = (0.35, 0.33, 0.3, 1) if TEX else base
        b.inputs["Mortar"].default_value = mortar
        col_out = b.outputs["Color"]
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.6
        bump.inputs["Distance"].default_value = 0.02
        inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(b.outputs["Fac"], inv.inputs[1])
        nt.links.new(inv.outputs[0], bump.inputs["Height"])
        normal_out = bump.outputs["Normal"]
        if TEX:
            # vertical grime streaks + dirt near ground
            n = _noise(nt, 3.0)
            mapn = nt.nodes.new("ShaderNodeMapping")
            mapn.inputs["Scale"].default_value = (6, 0.4, 1)
            nt.links.new(vec, mapn.inputs["Vector"])
            nt.links.new(mapn.outputs[0], n.inputs["Vector"])
            r = _ramp(nt, n.outputs["Fac"], 0.35, 0.75, (0.35, 0.35, 0.35, 1), (1, 1, 1, 1))
            col_out = _mix(nt, 1.0, col_out, r.outputs[0], "MULTIPLY")
            zr = _ramp(nt, sep.outputs["Z"], 0.0, 1.6, (0.35, 0.33, 0.3, 1), (1, 1, 1, 1))
            col_out = _mix(nt, 1.0, col_out, zr.outputs[0], "MULTIPLY")
        if SHADE:
            n2 = _noise(nt, 2.0)
            nt.links.new(vec, n2.inputs["Vector"])
            rr = _ramp(nt, n2.outputs["Fac"], 0.4, 0.7, (0.35, 0.35, 0.35, 1), (0.75, 0.75, 0.75, 1))
            rough_out = rr.outputs[0]

    elif kind == "ground":
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        col_out = base
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.35
        nb = _noise(nt, 40.0, 8, 0.7)
        nt.links.new(geo.outputs["Position"], nb.inputs["Vector"])
        nt.links.new(nb.outputs["Fac"], bump.inputs["Height"])
        normal_out = bump.outputs["Normal"]
        if TEX:
            n = _noise(nt, 0.6, 6, 0.65)
            nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
            dark = tuple(c * 0.45 for c in base[:3]) + (1,)
            r = _ramp(nt, n.outputs["Fac"], 0.3, 0.7, dark, base)
            col_out = r.outputs[0]
            vor = nt.nodes.new("ShaderNodeTexVoronoi")
            vor.feature = "DISTANCE_TO_EDGE"
            vor.inputs["Scale"].default_value = 2.2
            nt.links.new(geo.outputs["Position"], vor.inputs["Vector"])
            cr = _ramp(nt, vor.outputs["Distance"], 0.0, 0.005, (0.5, 0.5, 0.5, 1), (1, 1, 1, 1))
            col_out = _mix(nt, 1.0, col_out, cr.outputs[0], "MULTIPLY")
        if SHADE:
            # puddles: low-frequency noise -> mirror-smooth patches
            pn = _noise(nt, 0.35, 4, 0.5)
            nt.links.new(geo.outputs["Position"], pn.inputs["Vector"])
            pm = _ramp(nt, pn.outputs["Fac"], 0.46, 0.49)
            rr = _ramp(nt, pn.outputs["Fac"], 0.46, 0.49, (0.55, 0.55, 0.55, 1), (0.02, 0.02, 0.02, 1))
            rough_out = rr.outputs[0]
            col_out = _mix(nt, pm.outputs[0], col_out, (0.03, 0.03, 0.035, 1))
            fl = nt.nodes.new("ShaderNodeMath"); fl.operation = "MULTIPLY"
            inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"
            inv.inputs[0].default_value = 1.0
            nt.links.new(pm.outputs[0], inv.inputs[1])
            nt.links.new(nb.outputs["Fac"], fl.inputs[0])
            nt.links.new(inv.outputs[0], fl.inputs[1])
            nt.links.new(fl.outputs[0], bump.inputs["Height"])

    elif TEX and grime > 0 and not CLAY:
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        n = _noise(nt, 6.0)
        nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
        lo = 1.0 - grime
        r = _ramp(nt, n.outputs["Fac"], 0.3, 0.7, (lo, lo, lo, 1), (1, 1, 1, 1))
        col_out = _mix(nt, 1.0, base, r.outputs[0], "MULTIPLY")
        if SHADE:
            rr = _ramp(nt, n.outputs["Fac"], 0.3, 0.7,
                       (rough * 0.5,) * 3 + (1,), (min(1, rough * 1.3),) * 3 + (1,))
            rough_out = rr.outputs[0]

    if col_out is None:
        bsdf.inputs["Base Color"].default_value = base
    elif isinstance(col_out, tuple):
        bsdf.inputs["Base Color"].default_value = col_out
    else:
        nt.links.new(col_out, bsdf.inputs["Base Color"])
    if rough_out is not None and not CLAY:
        nt.links.new(rough_out, bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if normal_out is not None:
        nt.links.new(normal_out, bsdf.inputs["Normal"])
    if emit is not None and NIGHT:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    return mat

def glass_mat(name, lit=None, strength=0.0):
    if lit is not None and not NIGHT and not CLAY:
        # daytime "lit" windows read as warm curtains
        return make_mat(name, (0.75, 0.58, 0.3), 0.4, grime=0.3)
    m = make_mat(name, (0.02, 0.025, 0.03), 0.05, grime=0.0)
    if lit is not None and NIGHT:
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Emission Color"].default_value = (*lit, 1)
        b.inputs["Emission Strength"].default_value = strength
    return m

# ---------------------------------------------------------------- geometry helpers
def _obj(name, bm, mat, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    me.materials.append(mat)
    col.objects.link(ob)
    return ob

def box(name, c, s, mat, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
    ob = _obj(name, bm, mat)
    ob.location = c; ob.rotation_euler = rot
    return ob

def cyl(name, c, r, h, mat, rot=(0, 0, 0), r2=None, seg=24, caps=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, segments=seg, radius1=r,
                          radius2=r if r2 is None else r2, depth=h)
    ob = _obj(name, bm, mat, smooth=True)
    ob.location = c; ob.rotation_euler = rot
    return ob

def wire(name, p0, p1, sag, mat, r=0.02):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = 2
    sp = cu.splines.new("POLY")
    pts = 16
    sp.points.add(pts - 1)
    for i in range(pts):
        t = i / (pts - 1)
        p = Vector(p0).lerp(Vector(p1), t)
        p.z -= sag * 4 * t * (1 - t)
        sp.points[i].co = (*p, 1)
    ob = bpy.data.objects.new(name, cu)
    cu.materials.append(mat)
    col.objects.link(ob)

# ---------------------------------------------------------------- materials
M = {}
M["brickL"] = make_mat("brickL", (0.36, 0.13, 0.08), 0.75, kind="brick", axis="x")
M["brickR"] = make_mat("brickR", (0.30, 0.12, 0.08), 0.75, kind="brick", axis="x")
M["brickEnd"] = make_mat("brickEnd", (0.55, 0.34, 0.28), 0.8, kind="brick", axis="y")
M["ground"] = make_mat("ground", (0.08, 0.08, 0.085), 0.6, kind="ground")
M["trim"] = make_mat("trim", (0.62, 0.62, 0.6), 0.7, grime=0.4)
M["pipe"] = make_mat("pipe", (0.15, 0.17, 0.17), 0.35, 0.6, grime=0.5)
M["iron"] = make_mat("iron", (0.03, 0.03, 0.03), 0.4, 0.8, grime=0.4)
M["can"] = make_mat("can", (0.6, 0.6, 0.6), 0.3, 1.0, grime=0.7)
M["bag"] = make_mat("bag", (0.02, 0.02, 0.022), 0.25, grime=0.2)
M["wood"] = make_mat("wood", (0.45, 0.33, 0.2), 0.8, grime=0.6)
M["cardboard"] = make_mat("cardboard", (0.5, 0.38, 0.24), 0.9, grime=0.5)
M["bottle"] = make_mat("bottle", (0.04, 0.2, 0.06), 0.05, grime=0.0)
M["metalbox"] = make_mat("metalbox", (0.55, 0.57, 0.57), 0.35, 0.7, grime=0.6)
M["door"] = make_mat("door", (0.12, 0.18, 0.15), 0.6, grime=0.6)
M["lampshade"] = make_mat("lampshade", (0.08, 0.2, 0.15), 0.3, 0.7, grime=0.3)
M["bulb"] = make_mat("bulb", (1, 0.9, 0.7), 0.3, emit=(1.0, 0.75, 0.45), emit_strength=60)
M["leaf"] = make_mat("leaf", (0.35, 0.2, 0.08), 0.7, grime=0.4)
M["wire"] = make_mat("wire", (0.02, 0.02, 0.02), 0.5, grime=0.0)
M["glass"] = glass_mat("glass")
M["glassWarm"] = glass_mat("glassWarm", (1.0, 0.62, 0.3), 6)
M["glassBlue"] = glass_mat("glassBlue", (0.25, 0.45, 1.0), 3)

# ---------------------------------------------------------------- the alley
box("ground", (0, END / 2 - 2, -0.05), (2 * W + 1, END + 6, 0.1), M["ground"])
box("wallL", (-W - 0.5, END / 2 - 3, H / 2), (1, END + 6, H), M["brickL"])
box("wallR", (W + 0.5, END / 2 - 3, H / 2), (1, END + 6, H), M["brickR"])
box("endBldg", (0, END + 0.5, H / 2 - 1), (2 * W + 6, 1, H - 2), M["brickEnd"])
# far street gap / sidewalk band
box("curb", (0, END - 0.3, 0.05), (2 * W, 0.6, 0.1), M["trim"])

def window(name, pos, normal, w, h, glass):
    x, y, z = pos
    t = 0.06
    if normal == "y":         # on end building, facing -y
        box(name + "g", (x, y - 0.02, z), (w, 0.04, h), glass)
        box(name + "sill", (x, y - 0.1, z - h / 2 - 0.06), (w + 0.3, 0.2, 0.1), M["trim"])
        box(name + "lint", (x, y - 0.06, z + h / 2 + 0.08), (w + 0.2, 0.12, 0.14), M["trim"])
        for dx in (-w / 2, 0, w / 2):
            box(name + "mv%.1f" % dx, (x + dx, y - 0.05, z), (t, 0.08, h), M["trim"])
        for dz in (-h / 2, 0, h / 2):
            box(name + "mh%.1f" % dz, (x, y - 0.05, z + dz), (w, 0.08, t), M["trim"])
    else:                     # on side walls; normal = +1 (left wall) / -1 (right wall)
        s = normal
        box(name + "g", (x + s * 0.02, y, z), (0.04, w, h), glass)
        box(name + "sill", (x + s * 0.1, y, z - h / 2 - 0.06), (0.2, w + 0.3, 0.1), M["trim"])
        for dy in (-w / 2, 0, w / 2):
            box(name + "mv%.1f" % dy, (x + s * 0.05, y + dy, z), (0.08, t, h), M["trim"])
        for dz in (-h / 2, 0, h / 2):
            box(name + "mh%.1f" % dz, (x + s * 0.05, y, z + dz), (0.08, w, t), M["trim"])

lit = {(1, 1), (2, 0)}
for i, wx in enumerate((-1.6, 0, 1.6)):
    for j, wz in enumerate((2.8, 5.6, 8.4)):
        g = M["glassWarm"] if (i, j) in lit or (i, j) == (0, 2) and False else M["glass"]
        window("ew%d%d" % (i, j), (wx, END, wz), "y", 0.95, 1.5, g)
box("endBand", (0, END - 0.06, 7.0), (2 * W, 0.12, 0.15), M["trim"])

window("rw1", (W, 2.5, 4.2), -1, 1.1, 1.7, M["glassBlue"])
window("rw2", (W, 6.0, 7.5), -1, 1.0, 1.6, M["glass"])
window("lw1", (-W, 13.0, 4.0), 1, 0.9, 1.4, M["glass"])
window("lw2", (-W, 4.0, 8.0), 1, 1.0, 1.5, M["glass"])

# door + electric box on the left wall
box("doorFrame", (-W + 0.04, 9.0, 1.15), (0.08, 1.2, 2.3), M["trim"])
box("door", (-W + 0.06, 9.0, 1.1), (0.06, 1.0, 2.2), M["door"])
box("awning", (-W + 0.3, 9.0, 2.45), (0.6, 1.4, 0.08), M["metalbox"])
box("ebox", (-W + 0.12, 3.6, 2.2), (0.24, 0.6, 0.9), M["metalbox"])
cyl("econduit", (-W + 0.05, 3.6, 4.5), 0.03, 3.6, M["pipe"])

# drainpipes
for nm, x, y in (("dpL", -W + 0.12, 1.2), ("dpL2", -W + 0.12, 15.0),
                 ("dpR", W - 0.12, 10.0), ("dpR2", W - 0.12, 4.5)):
    cyl(nm, (x, y, H / 2), 0.07, H, M["pipe"], seg=16)
    cyl(nm + "shoe", (x + (0.1 if x < 0 else -0.1), y, 0.25), 0.07, 0.35, M["pipe"],
        rot=(0, math.radians(-40 if x < 0 else 40), 0), seg=16)

# street lamp (left wall)
LY, LZ = 4.2, 4.3
cyl("lampArm", (-W + 0.45, LY, LZ + 0.5), 0.03, 0.9, M["iron"], rot=(0, math.radians(90), 0))
cyl("lampDrop", (-W + 0.9, LY, LZ + 0.25), 0.03, 0.5, M["iron"])
cyl("lampShade", (-W + 0.9, LY, LZ - 0.05), 0.42, 0.22, M["lampshade"], r2=0.06, seg=32, caps=False)
cyl("lampBulb", (-W + 0.9, LY, LZ - 0.13), 0.33, 0.02, M["bulb"], seg=32)

# AC unit + fire escape (right wall)
box("ac", (W - 0.35, 3.2, 10.8), (0.7, 1.0, 0.7), M["metalbox"])
for k in range(3):
    pz = 3.6 + k * 3.0
    box("fePlat%d" % k, (W - 0.55, 12.0, pz), (1.1, 3.2, 0.05), M["iron"])
    box("feRail%d" % k, (W - 1.08, 12.0, pz + 0.9), (0.04, 3.2, 0.04), M["iron"])
    for b in range(17):
        cyl("feBar%d_%d" % (k, b), (W - 1.08, 10.4 + b * 0.2, pz + 0.45), 0.012, 0.9, M["iron"], seg=6)
    # stairs
    st = box("feStair%d" % k, (W - 0.6, 12.0, pz + 1.5), (0.6, 3.4, 0.05), M["iron"],
             rot=(math.atan2(3.0, 3.2), 0, 0))
box("feLadder", (W - 1.0, 10.6, 1.9), (0.04, 0.4, 2.6), M["iron"])

# overhead wires
for y0, z0, y1, z1, sag in ((2, 11, 4, 10.4, 0.8), (6, 12.5, 7, 12.0, 1.0),
                            (1, 9.5, 3, 9.0, 0.5), (9, 13, 8, 12.5, 0.6)):
    wire("w%.0f" % y0, (-W, y0, z0), (W, y1, z1), sag, M["wire"])

# trash cans + bags (left)
for k, (x, y) in enumerate(((-1.9, 5.4), (-1.75, 6.2))):
    cyl("can%d" % k, (x, y, 0.4), 0.32, 0.8, M["can"], r2=0.29)
    cyl("lid%d" % k, (x, y, 0.83), 0.35, 0.06, M["can"])

tex = bpy.data.textures.new("bagNoise", "CLOUDS")
tex.noise_scale = 0.12
def bag(name, c, s):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s[0], v.co.y * s[1], max(v.co.z, -0.6) * s[2]))
    ob = _obj(name, bm, M["bag"], smooth=True)
    ob.location = c
    ob.rotation_euler = (0, 0, random.uniform(0, 6.28))
    md = ob.modifiers.new("d", "DISPLACE"); md.texture = tex; md.strength = 0.22
    return ob
bag("bag1", (-1.6, 4.6, 0.3), (0.5, 0.45, 0.45))
bag("bag2", (-2.05, 4.1, 0.25), (0.4, 0.4, 0.38))
bag("bag3", (1.9, 8.2, 0.25), (0.45, 0.4, 0.38))
bag("bag4", (2.0, 9.0, 0.22), (0.35, 0.35, 0.3))

# pallet leaning on right wall + cardboard box + bottle
pal = bpy.data.objects.new("pallet", None); col.objects.link(pal)
for i in range(7):
    b = box("palSlat%d" % i, (0, -0.6 + i * 0.2, 0), (0.03, 0.12, 1.2), M["wood"]); b.parent = pal
for i in range(3):
    b = box("palRail%d" % i, (0.06, 0, -0.5 + i * 0.5), (0.09, 1.3, 0.1), M["wood"]); b.parent = pal
pal.location = (W - 0.32, 6.4, 0.62)
pal.rotation_euler = (0, math.radians(-14), 0)
box("cardbox", (1.75, 7.4, 0.25), (0.55, 0.5, 0.5), M["cardboard"], rot=(0, 0, 0.3))
box("flap", (1.5, 7.35, 0.55), (0.03, 0.5, 0.25), M["cardboard"], rot=(0, -0.6, 0.3))
cyl("bottle", (1.55, 7.1, 0.17), 0.04, 0.32, M["bottle"])
cyl("bottle2", (-0.9, 3.0, 0.04), 0.04, 0.3, M["bottle"], rot=(math.radians(90), 0, 0.8))

# drain grate
box("grate", (-0.4, 3.6, 0.002), (0.9, 0.45, 0.01), M["iron"])
for i in range(8):
    box("grBar%d" % i, (-0.8 + i * 0.11, 3.6, 0.008), (0.04, 0.45, 0.012), M["can"])

# leaves (one mesh)
bm = bmesh.new()
for i in range(260):
    x = random.uniform(-W + 0.1, W - 0.1); y = random.uniform(0.5, END - 1)
    a = random.uniform(0, 6.28); l = random.uniform(0.04, 0.08)
    pts = []
    for (u, v) in ((-1, -0.5), (1, -0.5), (1, 0.5), (-1, 0.5)):
        u *= l; v *= l * 0.6
        pts.append(bm.verts.new((x + u * math.cos(a) - v * math.sin(a),
                                 y + u * math.sin(a) + v * math.cos(a), 0.004)))
    bm.faces.new(pts)
_obj("leaves", bm, M["leaf"])

# ---------------------------------------------------------------- rain
if RAIN:
    rm = bpy.data.materials.new("rain")
    nt, bsdf, out = _nodes(rm)
    bsdf.inputs["Base Color"].default_value = (0.8, 0.85, 0.9, 1)
    bsdf.inputs["Roughness"].default_value = 0.3
    bsdf.inputs["Emission Color"].default_value = (0.6, 0.7, 0.85, 1)
    bsdf.inputs["Emission Strength"].default_value = 0.015
    bsdf.inputs["Alpha"].default_value = 0.5
    bm = bmesh.new()
    for i in range(5000):
        x = random.uniform(-W, W); y = random.uniform(0.8, END - 2)
        z = random.uniform(0, H); L = random.uniform(0.25, 0.55); w = 0.006
        tilt = 0.06
        vs = [bm.verts.new((x - w, y, z)), bm.verts.new((x + w, y, z)),
              bm.verts.new((x + w + tilt * L, y, z + L)), bm.verts.new((x - w + tilt * L, y, z + L))]
        bm.faces.new(vs)
    ob = _obj("rain", bm, rm)
    ob.visible_shadow = False
    # splash rings in puddles
    ring = make_mat("ring", (0.25, 0.27, 0.3), 0.1, grime=0.0)
    for i in range(35):
        bm = bmesh.new()
        r = random.uniform(0.03, 0.09)
        bmesh.ops.create_cone(bm, cap_ends=False, segments=20, radius1=r, radius2=r * 1.06, depth=0.004)
        o = _obj("ring%d" % i, bm, ring)
        o.location = (random.uniform(-2, 2), random.uniform(1.5, 12), 0.003)
        o.visible_shadow = False

# ---------------------------------------------------------------- lights & world
world = bpy.data.worlds.new("w"); scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
wn = world.node_tree
bg = wn.nodes.get("Background") or wn.nodes.new("ShaderNodeBackground")
wout = wn.nodes.get("World Output") or wn.nodes.new("ShaderNodeOutputWorld")
wn.links.new(bg.outputs[0], wout.inputs["Surface"])

def light(name, kind, loc, energy, color, rot=(0, 0, 0), **kw):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy; ld.color = color
    for k, v in kw.items():
        setattr(ld, k, v)
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc; ob.rotation_euler = rot
    col.objects.link(ob)
    return ob

if not NIGHT:
    bg.inputs["Color"].default_value = (0.75, 0.8, 0.88, 1) if not CLAY else (0.6, 0.7, 0.9, 1)
    bg.inputs["Strength"].default_value = 1.6
    light("sun", "SUN", (0, 0, 20), 1.2, (1, 0.97, 0.92),
          rot=(math.radians(25), math.radians(-15), 0), angle=math.radians(15))
else:
    bg.inputs["Color"].default_value = (0.012, 0.018, 0.04, 1)
    bg.inputs["Strength"].default_value = 1.0
    light("lampSpot", "SPOT", (-W + 0.9, LY, LZ - 0.16), 900, (1.0, 0.68, 0.38),
          spot_size=math.radians(120), spot_blend=0.6, shadow_soft_size=0.25)
    light("lampGlow", "POINT", (-W + 0.9, LY, LZ - 0.3), 60, (1.0, 0.7, 0.4), shadow_soft_size=0.3)
    light("blueWin", "AREA", (W - 0.7, 2.5, 5.4), 250, (0.3, 0.5, 1.0),
          rot=(0, math.radians(-50), 0), size=1.5)
    light("blueRim", "AREA", (W + 0.2, 1.0, 9.0), 120, (0.35, 0.5, 1.0),
          rot=(0, math.radians(-80), 0), size=3)
    for i, (wx, wz) in enumerate(((0, 5.6), (1.6, 2.8))):
        light("winL%d" % i, "AREA", (wx, END - 0.6, wz), 60, (1.0, 0.6, 0.3),
              rot=(math.radians(90), 0, 0), size=1.0)
    light("far", "AREA", (0, END - 2, 11), 120, (1.0, 0.6, 0.35),
          rot=(math.radians(30), 0, 0), size=4)

if FOG:
    vol = wn.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = 0.02
    vol.inputs["Anisotropy"].default_value = 0.35
    vol.inputs["Color"].default_value = (0.8, 0.8, 0.85, 1)
    wn.links.new(vol.outputs[0], wout.inputs["Volume"])

# ---------------------------------------------------------------- camera & render
cd = bpy.data.cameras.new("cam"); cd.lens = 20; cd.sensor_fit = "AUTO"
cam = bpy.data.objects.new("cam", cd); col.objects.link(cam)
cam.location = (0.15, -1.0, 1.25)
d = Vector((0, END, 4.4)) - cam.location
cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

r = scene.render
r.engine = "CYCLES"
r.resolution_x = RES_X; r.resolution_y = int(RES_X * 16 / 9); r.resolution_percentage = 100
r.filepath = OUT
r.image_settings.file_format = "PNG"
c = scene.cycles
c.device = "CPU"; c.samples = SAMPLES; c.use_adaptive_sampling = True
c.max_bounces = 6; c.volume_bounces = 0; c.transparent_max_bounces = 16
c.volume_step_rate = 4.0
try:
    c.use_denoising = True
except Exception:
    pass
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Base Contrast" if NIGHT else "None"
except Exception:
    pass
scene.view_settings.exposure = 0.3 if NIGHT else 0.0
bpy.ops.render.render(write_still=True)
print("DONE", OUT)
