# `koicad-cad` v0.1.0 完整用户指南（USER GUIDE）

> **`koicad-cad`** 是 KOICAD 生态的 **Build123d / OpenCASCADE B-Rep Text-to-CAD 零臃肿精确内核**。  
> 它将参数化 B-Rep 实体建模、AST 安全沙盒、真实 OpenCASCADE 体积干涉与接地支撑图质检、工业级多格式导出（STEP / DXF / PBR GLB / STL / BOM）、标准库 CLI 与可选 MCP Server 封装为独立轻量的 Python 包。

---

## 1. 架构定位与零臃肿隔离契约

- **定位**：专注**精确毫米级工程 B-Rep 实体与装配**（机械零件、家具框架、定制柜体、建筑壳体）。
- **核心依赖**：仅依赖 `build123d>=0.10.0`、`pydantic>=2.7`、`numpy>=2.0`、`trimesh>=4.0`、`ezdxf>=1.3`。
- **可选扩展**：
  - `koicad-cad[render]`：`matplotlib` + `pillow`（生成离线正交/等轴测验证图）
  - `koicad-cad[mcp]`：`mcp>=1.2.0`（暴露 `koicad-cad-mcp` 供 AI Agent 调用）
  - `koicad-cad[dev]`：完整开发与测试环境（含 `pytest`、`render`、`mcp` 依赖）
- **严格隔离**：零依赖 `koicad` 主仓、`koicad-sdf`、`koicad-rig`、`manifold3d`、`fastapi`、`uvicorn`、`google-genai` 或 `typer`（由 `tests/test_koicad_cad_isolation.py` 强制守护）。
- **坐标约定**：建模统一采用 **毫米（mm）、右手坐标系、+Z 朝上、底面落地 `Z = 0`**；导出 `.glb` 时自动转换为 glTF 标准的 **米（m）、+Y 朝上** 并生成世界坐标盒投影 UV。

---

## 2. 安装与快速开始

```bash
# 方式 A：从 PyPI 安装
pip install koicad-cad
# 若需 MCP Server（供 Cursor / Claude Code / Antigravity / Codex 调用）：
pip install "koicad-cad[mcp]"

# 方式 B：源码开发安装
git clone https://github.com/wsuw/koicad-cad.git
cd koicad-cad
uv sync --extra dev
uv run pytest -v
```

5 秒跑通第一个参数化模型：

```bash
# 查看实时权威 SDK 契约（支持 markdown / json）
koicad-cad doc --format markdown

# 构建、执行 OCCT 真实体积干涉+接地校验并导出全套工程文件
koicad-cad build examples/01_l_bracket.py --out-dir out/bracket --strict

# 仅参数覆盖 + 校验（不导出文件）
koicad-cad check examples/01_l_bracket.py --params '{"width": 120, "thickness": 8}'
```

---

## 3. 声明式建模 SDK 全能力详解

### 3.1 参数声明 `kc.param(...)` 与入口 `@kc.model(...)`

```python
import build123d as bd
import koicad_cad as kc

WIDTH = kc.param("width", 600.0, min=300.0, max=1200.0, step=20.0, unit="mm", desc="总宽")
DEPTH = kc.param("depth", 420.0, min=300.0, max=600.0, step=20.0, unit="mm", desc="总深")
THICK = kc.param("thickness", 18.0, min=12.0, max=30.0, step=2.0, unit="mm", desc="板厚")

@kc.model(name="modular_shelf", domain="furniture")
def build() -> kc.Assembly:
    asm = kc.Assembly("modular_shelf")
    w, d, t = float(WIDTH), float(DEPTH), float(THICK)

    # 左/右侧板（Z: 0..400）
    asm.add_part(bd.Pos(-w / 2 + t / 2, 0, 200) * bd.Box(t, d, 400), name="side_left", material="oak_wood")
    asm.add_part(bd.Pos( w / 2 - t / 2, 0, 200) * bd.Box(t, d, 400), name="side_right", material="oak_wood")
    # 顶/底板（夹在左右侧板之间，零干涉！）
    inner_w = w - 2 * t
    asm.add_part(bd.Pos(0, 0, t / 2) * bd.Box(inner_w, d, t), name="bottom_panel", material="oak_wood")
    asm.add_part(bd.Pos(0, 0, 400 - t / 2) * bd.Box(inner_w, d, t), name="top_panel", material="oak_wood")

    # 可选：声明 2D CNC 切割轮廓（自动导出到 profiles.dxf）
    asm.add_profile_2d(bd.Rectangle(inner_w, d), name="top_panel_cut")
    return asm
```

### 3.2 `Assembly` 全部声明能力

| 方法 | 作用 |
|---|---|
| `asm.add_part(shape, name, material="matte_steel", color=None, ...)` | 添加精确 B-Rep 实体零件（`snake_case` 命名，支持自定义十六进制 `color="#..."`） |
| `asm.add_profile_2d(face_or_sketch, name, ...)` | 注册 2D 工程切割轮廓，自动输出至 `profiles.dxf` |
| `asm.add_socket(name, kind, box_min, box_max, material, options)` | 声明式预留外部网格/软包/有机 SDF 挂点（供上层平台如 `koicad` 装配 `koicad-sdf` 或 Blender 软包） |
| `asm.mount(...)` | 声明式挂载外部子装配规范（`MountSpec` + `MountAnchor`） |

### 3.3 内置标准件库（`kc.cots.*`）与材质表

- **COTS 标准件**：通过 `koicad_cad.cots`（或 `kc.cots`）直接调用常用工业紧固件/五金/型材构件（具体清单随时通过 `koicad-cad doc --format markdown` 获取实时权威列表）。
- **内置 PBR 材质元数据（`MATERIAL_TABLE`）**：涵盖 `oak_wood`、`walnut_wood`、`plaster_white`、`linen_beige`、`velvet_gray`、`matte_steel`、`brushed_aluminum`、`dark_metal`、`chrome_polished`、`brass_brushed`、`clear_glass`、`concrete`、`porcelain_tile`、`ceramic_gloss` 等工程/室内常用材质。

---

## 4. 安全沙盒与 RLIMIT 隔离执行

`koicad-cad` 内置双层安全防线，可直接安全执行 AI / 用户生成的建模脚本：

1. **静态 AST 白名单校验（`validate_script_ast`）**：
   - 仅允许安全白名单模块（`build123d`、`koicad_cad`、`math`、`itertools`、`functools`、`dataclasses`、`typing` 等）；
   - 严禁 `os`、`sys`、`subprocess`、`pathlib`、`open`、`eval`、`exec`、`__import__` 及双下划线属性逃逸（如 `__subclasses__`、`__globals__`）。
2. **受限运行环境与子进程隔离（`SubprocessSandbox`）**：
   - 替换受限 `__builtins__`，支持独立子进程内存与超时上限（RLIMIT），单次崩溃不会污染宿主进程。

---

## 5. 真实 OCCT 几何质检与多格式导出

### 5.1 `inspect_assembly(built, check_grounding=True)`

- **B-Rep 拓扑合法性**：逐零件校验 `is_valid()` 与非零体积。
- **真实 OpenCASCADE 体积干涉检测**：先用 AABB 快速过滤，再对候选零件对执行精确 OCCT B-Rep 布尔求交，检出所有 `> 1.0 mm³` 的真实实体穿模并精确报告重叠体积（`InterferenceIssue`）。
- **接触支撑图接地检测（`check_grounding=True`）**：基于真实面接触拓扑构建 BFS 支撑图，从地面（`Z <= floor_tol_mm`）传播支撑连通性，精准识别悬空未支撑零件（`FloatingPartIssue`）。

### 5.2 `export_assembly(built, out_dir, formats=(...))`

| 格式标识 | 输出文件 | 说明 |
|---|---|---|
| `step` | `model.step` | 工业级 AP214/AP242 精确 B-Rep，可直接导入 SolidWorks / NX / Creo / Fusion / FreeCAD |
| `dxf` | `profiles.dxf` | 2D CNC / 激光切割平面轮廓 |
| `glb` | `model.glb` | 含 PBR 材质与自动世界坐标 Box UV 的二进制 glTF 2.0（米、+Y 朝上） |
| `stl` | `model.stl` | 二进制 3D 打印网格（毫米、+Z 朝上） |
| `bom` | `bom.json` / `bom.csv` | 零件清单（名称、材质、精确外包尺寸、体积、数量） |

---

## 6. Python API / CLI / MCP Server 全量参考

### Python API

```python
from koicad_cad import execute_script, inspect_assembly, export_assembly, build_script

built = execute_script(Path("examples/01_l_bracket.py").read_text(), param_overrides={"width": 120.0})
report = inspect_assembly(built, check_grounding=True)
assert report.passed, report.interferences
files = export_assembly(built, "out/bracket", formats=("step", "dxf", "glb", "stl", "bom"))
```

### CLI 命令

- `koicad-cad doc [--format markdown|json]`：输出最新 SDK 契约、材质表与建模规则。
- `koicad-cad check <script.py> [--params '{...}'] [--strict]`：沙盒执行 + 干涉/接地校验。
- `koicad-cad build <script.py> --out-dir <dir> [--formats step,glb,dxf,stl,bom] [--params '{...}'] [--strict]`：构建、质检并导出全套产物。

### AI Agent MCP Server（`koicad-cad-mcp`）

```json
{
  "mcpServers": {
    "koicad-cad": {
      "command": "uvx",
      "args": ["--from", "koicad-cad[mcp]", "koicad-cad-mcp"]
    }
  }
}
```

暴露 4 个确定性工具：`koicad_cad_docs`、`koicad_cad_validate`、`koicad_cad_extract_params`、`koicad_cad_build`。

---

## 7. 上线压测实测数据

| 压测项 | 实测结果 |
|---|---|
| 52 零件含布尔槽工业机架 B-Rep 构建 | **0.41 s** |
| 全量 OCCT 真实体积干涉 + 接触图接地质检 | **0.57 s**（0 干涉、0 悬空） |
| STEP + DXF + PBR GLB + STL + BOM 全格式导出 | **0.73 s** |
| AST 沙盒恶意逃逸攻防测试（6 类攻击载荷） | **6/6 全部拦截** |
| 隔离与核心测试套件（`pytest`） | **10/10 通过**，跨仓导入 **0 违规** |
