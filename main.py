import math
import os
import struct
import sys
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk


BACKGROUND = (24, 26, 32)            # canvas color
SHADOW = (8, 9, 12)                  # darkest color of the floor shadow
DEFAULT_COLOR = (90, 169, 230)       # object color

AMBIENT = 0.04                       # light that reaches every face
KEY_LIGHT = (-0.50, 0.80, -0.35)     # main light, in camera space (left, up, toward you)
KEY_STRENGTH = 0.95
FILL_LIGHT = (0.70, -0.15, -0.40)    # weaker light from the lower right
FILL_STRENGTH = 0.14
SPECULAR = 0.35                      # strength of the shiny highlight
SHININESS = 32                       # higher = smaller, sharper highlight

SPIN_SPEED = 0.5                     # auto-rotate speed, radians per second
NEAR = 0.05                          # nothing closer to the camera than this is drawn
GRID_EXTENT = 3.0                    # the floor grid fades out at this distance
GRID_STEP = 0.5                      # spacing of the floor grid lines

HELP = """Mouse
Left-drag: orbit around the model
Wheel: zoom in and out

Keyboard
1 to 8: built-in shapes
W: cycle render mode
Space: auto-rotate on or off
G: floor grid and shadow on or off
B: back-face culling on or off
C: object color
O: open an .obj or .stl file
R: reset the view
Arrow keys, + and -: orbit and zoom"""


# ---------------------------------------------------------------------------
# Vector and color helpers (vectors and colors are plain tuples)
# ---------------------------------------------------------------------------

def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def normalize(v):
    length = math.sqrt(dot(v, v))
    if length < 1e-12:
        return (0.0, 0.0, 0.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def mix(c1, c2, t):
    """Blend two RGB colors: t=0 gives c1, t=1 gives c2."""
    return tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def to_srgb(value):
    """Linear light intensity (clipped to 0..1) to a gamma-encoded 0..255 channel."""
    return int(255 * min(value, 1.0) ** (1 / 2.2) + 0.5)


# ---------------------------------------------------------------------------
# Meshes
# ---------------------------------------------------------------------------

def newell_normal(points):
    """Normal of a polygon by Newell's method. Its length is twice the polygon's area."""
    nx = ny = nz = 0.0
    for (x1, y1, z1), (x2, y2, z2) in zip(points, points[1:] + points[:1]):
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return (nx, ny, nz)


def is_closed(faces):
    """True if every edge is shared by exactly two faces that run it in opposite directions."""
    edges = {}
    for face in faces:
        for edge in zip(face, face[1:] + face[:1]):
            edges[edge] = edges.get(edge, 0) + 1
    return all(n == 1 and edges.get((b, a)) == 1 for (a, b), n in edges.items())


class Mesh:
    """Vertices plus faces. A face is a tuple of vertex indices, listed
    counter-clockwise as seen from outside the object."""

    def __init__(self, name, vertices, faces):
        self.name = name

        # Center the model and scale it to fit in a unit sphere, so every model
        # shows up at the same size and the camera can never end up inside it.
        xs, ys, zs = zip(*vertices)
        mid = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
        radius = max(math.dist(v, mid) for v in vertices) or 1.0
        self.vertices = [((x - mid[0]) / radius, (y - mid[1]) / radius, (z - mid[2]) / radius)
                         for x, y, z in vertices]
        self.faces = [tuple(f) for f in faces if len(f) >= 3]

        # The model never moves (the camera does), so face normals and centers
        # are worked out once here instead of on every frame.
        self.normals, self.centers = [], []
        volume = 0.0
        for face in self.faces:
            points = [self.vertices[i] for i in face]
            center = tuple(sum(p[k] for p in points) / len(points) for k in range(3))
            normal = newell_normal(points)
            volume += dot(center, normal)          # > 0 overall when faces point outward
            self.normals.append(normalize(normal))
            self.centers.append(center)

        # Back-face culling is only safe on a closed mesh whose faces point outward.
        self.cull_safe = volume > 0 and is_closed(self.faces)
        self.floor_y = min(v[1] for v in self.vertices)
        self.extent_x = max(abs(v[0]) for v in self.vertices)
        self.extent_z = max(abs(v[2]) for v in self.vertices)


# ---------------------------------------------------------------------------
# Built-in shapes
# ---------------------------------------------------------------------------

def circle(segments, radius=1.0):
    """Points (x, z) around a circle in the horizontal plane."""
    return [(radius * math.cos(2 * math.pi * j / segments),
             radius * math.sin(2 * math.pi * j / segments)) for j in range(segments)]


def make_cube():
    vertices = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
                (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]
    return Mesh("Cube", vertices, faces)


def make_sphere(segments=32, rings=16):
    vertices = [(0.0, 1.0, 0.0)]                                   # north pole
    for i in range(1, rings):
        phi = math.pi * i / rings
        y, r = math.cos(phi), math.sin(phi)
        vertices += [(x, y, z) for x, z in circle(segments, r)]
    vertices.append((0.0, -1.0, 0.0))                              # south pole
    south = len(vertices) - 1

    def at(ring, j):
        return 1 + (ring - 1) * segments + j % segments

    faces = []
    for j in range(segments):
        faces.append((0, at(1, j + 1), at(1, j)))
        faces.append((south, at(rings - 1, j), at(rings - 1, j + 1)))
        for i in range(1, rings - 1):
            faces.append((at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i + 1, j)))
    return Mesh("Sphere", vertices, faces)


def make_tube(name, frames, radius, sides):
    """Sweep a circle along a closed path given as (point, normal, binormal) frames."""
    vertices = []
    for (px, py, pz), n, b in frames:
        for j in range(sides):
            angle = 2 * math.pi * j / sides
            c, s = radius * math.cos(angle), radius * math.sin(angle)
            vertices.append((px + c * n[0] + s * b[0],
                             py + c * n[1] + s * b[1],
                             pz + c * n[2] + s * b[2]))
    steps = len(frames)
    faces = []
    for i in range(steps):
        i2 = (i + 1) % steps
        for j in range(sides):
            j2 = (j + 1) % sides
            faces.append((i * sides + j, i * sides + j2, i2 * sides + j2, i2 * sides + j))
    return Mesh(name, vertices, faces)


def make_torus(segments=36, sides=18):
    frames = []
    for x, z in circle(segments):
        frames.append(((x, 0.0, z), (x, 0.0, z), (0.0, 1.0, 0.0)))
    return make_tube("Torus", frames, 0.42, sides)


def make_torus_knot(p=2, q=3, segments=120, sides=10):
    def curve(t):
        r = 2 + math.cos(q * t)
        return (r * math.cos(p * t), r * math.sin(p * t), -math.sin(q * t))

    frames = []
    for i in range(segments):
        t = 2 * math.pi * i / segments
        ahead, behind = curve(t + 1e-4), curve(t - 1e-4)
        tangent = normalize((ahead[0] - behind[0], ahead[1] - behind[1], ahead[2] - behind[2]))
        outward = (math.cos(p * t), math.sin(p * t), 0.0)     # away from the knot's axis
        binormal = normalize(cross(tangent, outward))
        normal = cross(binormal, tangent)
        frames.append((curve(t), normal, binormal))
    return make_tube("Torus knot", frames, 0.55, sides)


def make_cylinder(segments=32):
    ring = circle(segments, 0.8)
    vertices = [(x, 1.0, z) for x, z in ring] + [(x, -1.0, z) for x, z in ring]
    n = segments
    faces = [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)]
    faces.append(tuple(range(n - 1, -1, -1)))     # top cap
    faces.append(tuple(range(n, 2 * n)))          # bottom cap
    return Mesh("Cylinder", vertices, faces)


def make_cone(segments=32):
    vertices = [(0.0, 1.0, 0.0)] + [(x, -1.0, z) for x, z in circle(segments)]
    faces = [(0, 1 + (j + 1) % segments, 1 + j) for j in range(segments)]
    faces.append(tuple(range(1, segments + 1)))   # base
    return Mesh("Cone", vertices, faces)


def make_pyramid():
    vertices = [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1), (0, 1, 0)]
    faces = [(0, 1, 2, 3), (1, 0, 4), (2, 1, 4), (3, 2, 4), (0, 3, 4)]
    return Mesh("Pyramid", vertices, faces)


def make_icosahedron():
    t = (1 + math.sqrt(5)) / 2
    vertices = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
                (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
                (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
             (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
             (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    return Mesh("Icosahedron", vertices, faces)


SHAPES = [
    ("Cube", make_cube),
    ("Sphere", make_sphere),
    ("Torus", make_torus),
    ("Cylinder", make_cylinder),
    ("Cone", make_cone),
    ("Pyramid", make_pyramid),
    ("Icosahedron", make_icosahedron),
    ("Torus knot", make_torus_knot),
]


# ---------------------------------------------------------------------------
# Loading model files
# ---------------------------------------------------------------------------

def read_obj(path):
    """Vertices and faces from a Wavefront .obj file (everything else is ignored)."""
    vertices, faces = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split("#")[0].split()
            if not parts:
                continue
            if parts[0] == "v" and len(parts) >= 4:
                vertices.append(tuple(float(c) for c in parts[1:4]))
            elif parts[0] == "f" and len(parts) >= 4:
                face = []
                for token in parts[1:]:                     # "7", "7/1", "7//3" or "7/1/3"
                    index = int(token.split("/")[0])
                    face.append(index - 1 if index > 0 else len(vertices) + index)
                faces.append(tuple(face))
    count = len(vertices)
    return vertices, [f for f in faces if all(0 <= i < count for i in f)]


def read_stl(path):
    """Triangles from a binary or text .stl file, with shared corners merged."""
    with open(path, "rb") as fh:
        data = fh.read()
    triangles = []
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        size = 84 + 50 * count
        if size == len(data) or (size < len(data) and not data.lstrip().startswith(b"solid")):
            for i in range(count):
                values = struct.unpack_from("<12f", data, 84 + 50 * i)
                triangles.append((values[3:6], values[6:9], values[9:12]))
    if not triangles:                                       # text STL
        corners = []
        for line in data.decode("utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0].lower() == "vertex":
                corners.append(tuple(float(c) for c in parts[1:4]))
        triangles = [corners[i:i + 3] for i in range(0, len(corners) - 2, 3)]

    vertices, faces, index = [], [], {}
    for triangle in triangles:
        face = []
        for corner in triangle:
            key = tuple(round(c, 6) for c in corner)
            if key not in index:
                index[key] = len(vertices)
                vertices.append(key)
            face.append(index[key])
        if len(set(face)) == 3:
            faces.append(tuple(face))
    return vertices, faces


def load_model(path):
    extension = os.path.splitext(path)[1].lower()
    if extension == ".obj":
        vertices, faces = read_obj(path)
    elif extension == ".stl":
        vertices, faces = read_stl(path)
    else:
        raise ValueError("Unsupported file type '%s'. Use an .obj or .stl file." % extension)
    if not vertices or not faces:
        raise ValueError("No faces were found in this file.")
    return Mesh(os.path.basename(path), vertices, faces)


# ---------------------------------------------------------------------------
# Camera
# ---------------------------------------------------------------------------

class OrbitCamera:
    """A camera that circles the origin and always looks at it."""

    MIN_DISTANCE = 1.6    # models fit in a unit sphere, so this keeps the camera outside
    MAX_DISTANCE = 12.0

    def __init__(self):
        self.fov = math.radians(45)
        self.reset()

    def reset(self):
        self.yaw = math.radians(35)
        self.pitch = math.radians(22)
        self.distance = 3.6

    def orbit(self, d_yaw, d_pitch):
        self.yaw = (self.yaw + d_yaw) % (2 * math.pi)
        self.pitch = max(-1.5, min(1.5, self.pitch + d_pitch))    # stop short of the poles

    def zoom(self, factor):
        self.distance = max(self.MIN_DISTANCE, min(self.MAX_DISTANCE, self.distance * factor))

    def basis(self):
        """Camera position plus its right, up and forward directions, in world space."""
        cos_pitch = math.cos(self.pitch)
        eye = (self.distance * cos_pitch * math.sin(self.yaw),
               self.distance * math.sin(self.pitch),
               self.distance * cos_pitch * math.cos(self.yaw))
        forward = normalize((-eye[0], -eye[1], -eye[2]))
        right = normalize(cross(forward, (0.0, 1.0, 0.0)))
        up = cross(right, forward)
        return eye, right, up, forward


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

def build_floor(mesh):
    """A soft contact shadow (stacked ellipses) and a grid that fades with distance."""
    rx, rz = max(mesh.extent_x, 0.3), max(mesh.extent_z, 0.3)

    def shadow(x, z):
        e = math.hypot(x / rx, z / rz)
        return 0.75 * max(0.0, 1.0 - e / 1.35) ** 1.5

    rings, step = [], 1.35 / 8
    for i in range(8):
        size = 1.35 - i * step
        color = rgb_to_hex(mix(BACKGROUND, SHADOW, shadow(rx * (size - step / 2), 0.0)))
        rings.append(([(x * rx * size, z * rz * size) for x, z in circle(40)], color))

    segments = []
    n = round(GRID_EXTENT / GRID_STEP)
    ticks = [i * GRID_STEP for i in range(-n, n + 1)]
    for a in ticks:
        for b0, b1 in zip(ticks, ticks[1:]):
            for x0, z0, x1, z1 in ((a, b0, a, b1), (b0, a, b1, a)):
                mx, mz = (x0 + x1) / 2, (z0 + z1) / 2
                fade = 1.0 - math.hypot(mx, mz) / GRID_EXTENT
                if fade > 0:
                    line = mix(BACKGROUND, (255, 255, 255), 0.12 * fade)
                    segments.append((x0, z0, x1, z1, rgb_to_hex(mix(line, SHADOW, shadow(mx, mz)))))
    return rings, segments


class ItemPool:
    """Canvas items that are reused from frame to frame. tkinter is several times
    faster at moving and recoloring existing items than at deleting everything
    and creating new items on every frame."""

    def __init__(self, canvas, kind, tag):
        self.canvas = canvas
        self.kind = kind            # "polygon" or "line"
        self.tag = tag
        self.items = []
        self.shown = 0

    def show(self, shapes):
        """Show a list of (coords, fill, outline), bottom-most first, and hide
        the leftover items. Returns True if new items had to be created."""
        canvas = self.canvas
        grew = len(shapes) > len(self.items)
        while len(self.items) < len(shapes):
            if self.kind == "polygon":
                self.items.append(canvas.create_polygon(0, 0, 0, 0, 0, 0, tags=self.tag))
            else:
                self.items.append(canvas.create_line(0, 0, 0, 0, tags=self.tag))
        coords, configure = canvas.coords, canvas.itemconfigure
        for item, (points, fill, outline) in zip(self.items, shapes):
            coords(item, points)
            if self.kind == "polygon":
                configure(item, fill=fill, outline=outline, state="normal")
            else:
                configure(item, fill=fill, state="normal")
        for item in self.items[len(shapes):self.shown]:
            configure(item, state="hidden")
        self.shown = len(shapes)
        return grew


class Renderer:
    """Draws a Mesh onto a tkinter Canvas."""

    MODES = ("Shaded", "Shaded + edges", "Wireframe")

    def __init__(self, canvas):
        self.canvas = canvas
        self.mode = 0
        self.cull = True
        self.show_floor = True
        self.set_color(DEFAULT_COLOR)
        self._floor_for = None
        self._floor = None
        # One pool per layer, listed bottom to top.
        self.layers = [ItemPool(canvas, "polygon", "shadow"),
                       ItemPool(canvas, "line", "grid"),
                       ItemPool(canvas, "polygon", "model")]

    def set_color(self, rgb):
        self.color = tuple(rgb)
        # Lighting is worked out in linear light, then gamma-encoded for the screen.
        self.color_linear = tuple((c / 255) ** 2.2 for c in rgb)
        self.palette = {}                       # lighting level -> (fill, outline) colors
        near, far = mix(rgb, (255, 255, 255), 0.35), mix(rgb, BACKGROUND, 0.8)
        self.wire_colors = [rgb_to_hex(mix(near, far, i / 31)) for i in range(32)]

    def _face_colors(self, level):
        """Fill and outline colors for a face with the given (light, specular, edges) level."""
        light, spec = (level[0] + 0.5) / 128, level[1] / 64
        rgb = [to_srgb(c * light + spec) for c in self.color_linear]
        fill = rgb_to_hex(rgb)
        return fill, rgb_to_hex([c * 3 // 5 for c in rgb]) if level[2] else fill

    def draw(self, mesh, camera, width, height):
        """Draw one frame and return how many faces were drawn."""
        eye, right, up, forward = camera.basis()
        ex, ey, ez = eye
        rx, ry, rz = right
        ux, uy, uz = up
        fx, fy, fz = forward
        focal = 0.5 * height / math.tan(camera.fov / 2)
        cx, cy = 0.5 * width, 0.5 * height

        def project(x, y, z):
            """World point to screen (x, y), or None if it is behind the camera."""
            dx, dy, dz = x - ex, y - ey, z - ez
            depth = dx * fx + dy * fy + dz * fz
            if depth < NEAR:
                return None
            k = focal / depth
            return cx + (dx * rx + dy * ry + dz * rz) * k, cy - (dx * ux + dy * uy + dz * uz) * k

        shadow, grid = [], []
        if self.show_floor and ey > mesh.floor_y:       # the floor is hidden from below
            shadow, grid = self._floor_shapes(mesh, project)

        # 1. Project every vertex (the camera stays outside the model, so all are in front).
        screen = []
        for x, y, z in mesh.vertices:
            dx, dy, dz = x - ex, y - ey, z - ez
            k = focal / max(dx * fx + dy * fy + dz * fz, NEAR)
            screen.append((cx + (dx * rx + dy * ry + dz * rz) * k,
                           cy - (dx * ux + dy * uy + dz * uz) * k))

        # The lights move with the camera, so turn their directions into world space.
        def to_world(v):
            return normalize((v[0] * rx + v[1] * ux + v[2] * fx,
                              v[0] * ry + v[1] * uy + v[2] * fy,
                              v[0] * rz + v[1] * uz + v[2] * fz))

        kx, ky, kz = to_world(KEY_LIGHT)
        lx, ly, lz = to_world(FILL_LIGHT)
        hx, hy, hz = normalize((kx - fx, ky - fy, kz - fz))   # halfway between light and viewer

        wireframe = self.mode == 2
        edges = self.mode == 1
        cull = self.cull and not wireframe
        palette = self.palette
        nearest = camera.distance - 1.0      # the model's depth range is distance +/- 1
        polygons = []
        for face, (nx, ny, nz), (px, py, pz) in zip(mesh.faces, mesh.normals, mesh.centers):
            vx, vy, vz = px - ex, py - ey, pz - ez
            if nx * vx + ny * vy + nz * vz >= 0:          # 2. Cull faces pointing away
                if cull:
                    continue
                nx, ny, nz = -nx, -ny, -nz                # or light their back side
            depth = vx * fx + vy * fy + vz * fz
            points = [c for i in face for c in screen[i]]

            if wireframe:                                  # nearer lines are brighter
                shade = int(15.5 * (depth - nearest))
                color = self.wire_colors[min(31, max(0, shade))]
                polygons.append((depth, points, "", color))
                continue

            # 3. Shade: ambient + diffuse from two lights + a specular highlight.
            diffuse = (KEY_STRENGTH * max(nx * kx + ny * ky + nz * kz, 0.0) +
                       FILL_STRENGTH * max(nx * lx + ny * ly + nz * lz, 0.0))
            half = nx * hx + ny * hy + nz * hz
            spec = SPECULAR * half ** SHININESS if half > 0 else 0.0
            # Round the lighting to fine steps so the same few hundred colors come
            # back frame after frame: tkinter is much slower with brand-new colors.
            level = (int((AMBIENT + diffuse) * 128), int(spec * 64), edges)
            colors = palette.get(level) or palette.setdefault(level, self._face_colors(level))
            polygons.append((depth, points) + colors)

        # 4. Paint from far to near.
        polygons.sort(key=lambda item: item[0], reverse=True)
        grew = False
        for pool, shapes in zip(self.layers, (shadow, grid, [p[1:] for p in polygons])):
            grew = pool.show(shapes) or grew
        if grew:                                  # keep new items in their own layer
            for pool in self.layers:
                self.canvas.tag_raise(pool.tag)
        return len(polygons)

    def _floor_shapes(self, mesh, project):
        """Screen shapes for the floor shadow (polygons) and grid (lines)."""
        if self._floor_for is not mesh:                    # only changes with the model
            self._floor_for, self._floor = mesh, build_floor(mesh)
        rings, segments = self._floor
        y = mesh.floor_y
        shadow, grid = [], []
        for ring, color in rings:
            points = []
            for x, z in ring:
                p = project(x, y, z)
                if p is None:
                    break
                points.extend(p)
            else:
                shadow.append((points, color, color))
        for x0, z0, x1, z1, color in segments:
            a, b = project(x0, y, z0), project(x1, y, z1)
            if a and b:
                grid.append((a + b, color, None))
        return shadow, grid


# ---------------------------------------------------------------------------
# Application window
# ---------------------------------------------------------------------------

class App:
    """A toolbar, the 3D view and a status bar."""

    def __init__(self, root, path=None):
        self.root = root
        self.camera = OrbitCamera()
        self.mesh = None
        self.cache = {}             # built-in shapes, made on first use
        self.dirty = True           # True when the view needs redrawing
        self.drag_from = None       # last mouse position while dragging
        self.drawn = 0
        self.frame_ms = 0.0
        self.status_time = 0.0
        self.last_tick = time.perf_counter()

        root.title("Simple 3D Renderer")
        root.geometry("1060x720")
        root.minsize(640, 400)
        self._build_ui()
        self.renderer = Renderer(self.canvas)

        if path:
            self.open_path(path)
        if self.mesh is None:
            self.select_shape(len(SHAPES) - 1)
        self.canvas.focus_set()
        self._tick()

    # -- layout --------------------------------------------------------------

    def _build_ui(self):
        style = ttk.Style(self.root)
        if self.root.tk.call("tk", "windowingsystem") == "x11":
            style.theme_use("clam")

        self.shape_var = tk.StringVar()
        self.mode_var = tk.StringVar(value=Renderer.MODES[0])
        self.spin_var = tk.BooleanVar(value=True)
        self.floor_var = tk.BooleanVar(value=True)

        bar = ttk.Frame(self.root, padding=(8, 6))
        bar.pack(side="top", fill="x")
        ttk.Label(bar, text="Shape").pack(side="left")
        self.shape_box = ttk.Combobox(bar, textvariable=self.shape_var, state="readonly",
                                      width=14, values=[name for name, _ in SHAPES],
                                      takefocus=False)
        self.shape_box.pack(side="left", padx=(4, 6))
        self.shape_box.bind("<<ComboboxSelected>>",
                            lambda e: self.select_shape(self.shape_box.current()))
        ttk.Button(bar, text="Open model...", command=self.open_dialog,
                   takefocus=False).pack(side="left", padx=(0, 16))

        ttk.Label(bar, text="Mode").pack(side="left")
        mode_box = ttk.Combobox(bar, textvariable=self.mode_var, state="readonly", width=14,
                                values=Renderer.MODES, takefocus=False)
        mode_box.pack(side="left", padx=(4, 16))
        mode_box.bind("<<ComboboxSelected>>", lambda e: self.set_mode(mode_box.current()))

        ttk.Checkbutton(bar, text="Auto-rotate", variable=self.spin_var,
                        takefocus=False).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(bar, text="Floor", variable=self.floor_var, command=self.refresh,
                        takefocus=False).pack(side="left", padx=(0, 16))
        ttk.Button(bar, text="Color...", command=self.pick_color,
                   takefocus=False).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Reset view", command=self.reset_view,
                   takefocus=False).pack(side="left")

        status = ttk.Frame(self.root, padding=(8, 3))
        status.pack(side="bottom", fill="x")
        self.status = ttk.Label(status)
        self.status.pack(side="left")
        ttk.Label(status, foreground="#808080",
                  text="Drag: orbit    Wheel: zoom    H: all controls").pack(side="right")

        self.canvas = tk.Canvas(self.root, background=rgb_to_hex(BACKGROUND),
                                highlightthickness=0, cursor="fleur")
        self.canvas.pack(side="top", fill="both", expand=True)

        c = self.canvas
        c.bind("<Configure>", lambda e: self.refresh())
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<MouseWheel>", lambda e: self.zoom(1 / 1.1 if e.delta > 0 else 1.1))
        c.bind("<Button-4>", lambda e: self.zoom(1 / 1.1))     # wheel on Linux
        c.bind("<Button-5>", lambda e: self.zoom(1.1))
        c.bind("<Key>", self._on_key)

    # -- actions ---------------------------------------------------------------

    def refresh(self):
        self.dirty = True

    def select_shape(self, index):
        name, make = SHAPES[index]
        if name not in self.cache:
            self.cache[name] = make()
        self.shape_box.current(index)
        self.set_mesh(self.cache[name])

    def set_mesh(self, mesh):
        self.mesh = mesh
        self.renderer.cull = mesh.cull_safe     # open or inside-out models need both sides
        self.root.title("Simple 3D Renderer - " + mesh.name)
        self.status_time = 0.0
        self.refresh()
        self.canvas.focus_set()

    def open_dialog(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Open a 3D model",
            filetypes=[("3D models", "*.obj *.stl"), ("All files", "*.*")])
        if path:
            self.open_path(path)
        self.canvas.focus_set()

    def open_path(self, path):
        try:
            mesh = load_model(path)
        except Exception as error:                 # show any read problem to the user
            messagebox.showerror("Could not open the model", "%s\n\n%s" % (path, error),
                                 parent=self.root)
            return
        if len(mesh.faces) > 20000:
            self.spin_var.set(False)                # big models draw slowly in tkinter
        self.shape_var.set(mesh.name)
        self.set_mesh(mesh)

    def set_mode(self, index):
        self.renderer.mode = index
        self.mode_var.set(Renderer.MODES[index])
        self.status_time = 0.0
        self.refresh()
        self.canvas.focus_set()

    def pick_color(self):
        _, color = colorchooser.askcolor(color=rgb_to_hex(self.renderer.color),
                                         parent=self.root, title="Object color")
        if color:
            self.renderer.set_color([v // 257 for v in self.root.winfo_rgb(color)])
            self.refresh()
        self.canvas.focus_set()

    def reset_view(self):
        self.camera.reset()
        self.refresh()
        self.canvas.focus_set()

    def zoom(self, factor):
        self.camera.zoom(factor)
        self.refresh()

    # -- input ---------------------------------------------------------------

    def _on_press(self, event):
        self.canvas.focus_set()
        self.drag_from = (event.x, event.y)

    def _on_drag(self, event):
        if self.drag_from:
            dx, dy = event.x - self.drag_from[0], event.y - self.drag_from[1]
            self.drag_from = (event.x, event.y)
            self.camera.orbit(-0.01 * dx, 0.01 * dy)
            self.refresh()

    def _on_release(self, event):
        self.drag_from = None

    def _on_key(self, event):
        key = event.keysym.lower()
        arrows = {"left": (0.08, 0), "right": (-0.08, 0), "up": (0, -0.08), "down": (0, 0.08)}
        if len(key) == 1 and "1" <= key <= str(len(SHAPES)):
            self.select_shape(int(key) - 1)
        elif key in arrows:
            self.camera.orbit(*arrows[key])
            self.refresh()
        elif key in ("plus", "equal", "kp_add"):
            self.zoom(1 / 1.1)
        elif key in ("minus", "underscore", "kp_subtract"):
            self.zoom(1.1)
        elif key == "w":
            self.set_mode((self.renderer.mode + 1) % len(Renderer.MODES))
        elif key == "space":
            self.spin_var.set(not self.spin_var.get())
        elif key == "g":
            self.floor_var.set(not self.floor_var.get())
            self.refresh()
        elif key == "b":
            self.renderer.cull = not self.renderer.cull
            self.status_time = 0.0
            self.refresh()
        elif key == "c":
            self.pick_color()
        elif key == "o":
            self.open_dialog()
        elif key == "r":
            self.reset_view()
        elif key == "h":
            messagebox.showinfo("Controls", HELP, parent=self.root)

    # -- frame loop ----------------------------------------------------------

    def _tick(self):
        start = time.perf_counter()
        dt = min(start - self.last_tick, 0.1)
        self.last_tick = start
        if self.spin_var.get() and self.drag_from is None:
            self.camera.orbit(-SPIN_SPEED * dt, 0)
            self.dirty = True
        if self.dirty and self.root.state() != "iconic":
            self.dirty = False
            self._render()
        spent_ms = (time.perf_counter() - start) * 1000
        self.root.after(max(1, int(16 - spent_ms)), self._tick)    # aim for ~60 fps

    def _render(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.mesh is None or width < 2 or height < 2:
            return
        start = time.perf_counter()
        self.renderer.show_floor = self.floor_var.get()
        self.drawn = self.renderer.draw(self.mesh, self.camera, width, height)
        self.canvas.update_idletasks()              # include tkinter's own drawing time
        self.frame_ms = (time.perf_counter() - start) * 1000

        if start - self.status_time > 0.25:         # refresh the numbers 4 times a second
            self.status_time = start
            m = self.mesh
            parts = [m.name,
                     "%s vertices" % format(len(m.vertices), ","),
                     "%s faces (%s drawn)" % (format(len(m.faces), ","), format(self.drawn, ",")),
                     "%.1f ms per frame" % self.frame_ms]
            if not self.renderer.cull:
                parts.append("back-face culling off")
            self.status.configure(text="   ·   ".join(parts))


def main():
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
