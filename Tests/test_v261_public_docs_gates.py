"""Verify the public portal, documentation links, and release visuals."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

import pytest
from PIL import Image, ImageChops, ImageSequence


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ('README.md', 'README_zh.md', 'web/README.md')
DOCUMENTATION = PUBLIC + (
    'RESEARCH_PORTFOLIO.md',
    'SECURITY.md',
    'CONTRIBUTING.md',
    'docs/ASSET_INHERITANCE.md',
    'docs/INDEX.md',
    'docs/architecture/ARCHITECTURE.md',
)
FORBIDDEN = (
    'Plan v', 'Track A', 'Track B', 'Track R',
    'v2.5.1', 'v2.6.0', 'v2.5.0', 'v2.4.0', 'v2.3.0', 'v2.2.1', 'v2.1.0',
    'v1.7', 'v1.8', 'v1.9', 'v2.0',
    'CoRe-Sched', 'CVCR-IR', 'CVCR', 'AHG-RL', 'V19', 'V20.1', 'HJ-CoOpt',
    'BMF-FJ', 'SG-LADP', 'CA-SG-LADP', 'EA-CPSIPP', 'MesoTE-Flow', 'DETA',
    'LEBA', 'RAMP', 'OCCMPC', 'fig1_core_sched_overview', 'layout.png',
    'Wilcoxon', 'p_holm', 'blind confirmation', 'ablation',
    'Research Evidence', 'Statistical Significance',
)
ASSETS = (
    ('docs/assets/hero_banner.png', 'PNG'),
    ('docs/assets/social_preview.png', 'PNG'),
    ('docs/assets/console_hero.png', 'PNG'),
    ('docs/assets/console_ie_workbench.png', 'PNG'),
    ('docs/assets/console_map_ab.png', 'PNG'),
    ('docs/assets/console_hil_twin.png', 'PNG'),
    ('docs/assets/gazebo_twin_gallery.png', 'PNG'),
    ('docs/assets/workshop_macro_zoning.png', 'PNG'),
    ('docs/assets/fleet_coordination_demo.gif', 'GIF'),
    ('docs/assets/docking_simulation.png', 'PNG'),
    ('docs/assets/system_architecture_3d.png', 'PNG'),
    ('docs/assets/system_architecture.svg', 'SVG'),
    ('results/figures/gazebo_overview.png', 'PNG'),
)
MARKDOWN_LINK = re.compile(r'''!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s)]+))(?:\s+["'][^\n]*?["'])?\s*\)''')
HTML_REF = re.compile(r'''(?:src|href)=["']([^"'#?]+)(?:[#?][^"']*)?["']''')
WINDOWS_HOST_PATH = re.compile(r'(?i)\b[a-z]:[\\/]+(?=[^\s"\'])')


@pytest.mark.parametrize(('name', 'titles'), [
    ('README.md', (
        'Overview', 'Capabilities', 'Industrial Applications', 'System Architecture',
        'Research Areas', 'Quick Start', 'Documentation', 'License & Acknowledgements',
    )),
    ('README_zh.md', (
        '项目概览', '核心能力', '工业应用场景', '系统架构',
        '研究领域', '快速开始', '文档导航', '许可证与致谢',
    )),
])
def test_homepage_sections(name, titles):
    text = (ROOT / name).read_text(encoding='utf-8')
    assert len(text.splitlines()) <= 260
    assert re.findall(r'^## (.+)$', text, re.MULTILINE) == [
        f'{number:02d}. {title}' for number, title in enumerate(titles, 1)
    ]


@pytest.mark.parametrize('name', PUBLIC)
def test_public_restraint(name):
    text = (ROOT / name).read_text(encoding='utf-8')
    found = [term for term in FORBIDDEN if term.casefold() in text.casefold()]
    found.extend(re.findall(r'\bP[0-7](?!\d)', text, re.IGNORECASE))
    assert not found, f'{name} exposes {found}'


@pytest.mark.parametrize('name', DOCUMENTATION)
def test_relative_markdown_targets_exist(name):
    document = ROOT / name
    text = document.read_text(encoding='utf-8')
    for match in MARKDOWN_LINK.finditer(text):
        href = match[1] or match[2]
        target = urlsplit(href)
        if target.scheme or target.netloc or not target.path:
            continue
        assert (document.parent / unquote(target.path)).exists(), f'{name}: {href}'
    for match in HTML_REF.finditer(text):
        href = match.group(1)
        target = urlsplit(href)
        if target.scheme or target.netloc or not target.path:
            continue
        assert (document.parent / unquote(target.path)).exists(), f'{name} (html): {href}'


@pytest.mark.parametrize(('name', 'file_format'), ASSETS)
def test_visual_assets(name, file_format):
    path = ROOT / name
    assert path.is_file() and path.stat().st_size > 0
    if file_format == 'SVG':
        root = ElementTree.parse(path).getroot()
        assert root.tag == '{http://www.w3.org/2000/svg}svg'
        assert root.attrib['viewBox'] == '0 0 1100 540'
        return

    with Image.open(path) as image:
        assert image.format == file_format
        image.verify()
    with Image.open(path) as image:
        image.load()
        rgb = image.convert('RGB')
        assert any(low != high for low, high in rgb.getextrema())
        if path.name in {'console_hero.png', 'hero_banner.png', 'gazebo_twin_gallery.png'}:
            assert image.width >= 1200
        if path.name == 'social_preview.png':
            assert image.size == (1280, 640)
        if file_format == 'GIF':
            assert image.size in {(1000, 560), (1200, 680)}
            assert path.stat().st_size < 3_500_000
            assert image.info.get('loop') == 0
            assert 60 <= image.n_frames <= 80
            elapsed_ms = 0
            changed = False
            for frame in ImageSequence.Iterator(image):
                elapsed_ms += frame.info['duration']
                changed |= ImageChops.difference(rgb, frame.convert('RGB')).getbbox() is not None
            assert changed and 5_000 <= elapsed_ms <= 8_000
            assert 10 <= image.n_frames * 1_000 / elapsed_ms <= 12


@pytest.mark.parametrize('name', DOCUMENTATION + (
    'CHANGELOG.md', 'pyproject.toml', 'docs/assets/system_architecture.svg',
    'Tests/test_v261_public_docs_gates.py',
))
def test_repository_text_has_no_windows_host_paths(name):
    text = (ROOT / name).read_text(encoding='utf-8')
    assert WINDOWS_HOST_PATH.search(text) is None, name


def test_web_server_omits_retired_layout():
    assert 'wheelset-1' not in (ROOT / 'web/server.py').read_text(encoding='utf-8')


@pytest.mark.parametrize('name', ['README.md', 'README_zh.md', 'CHANGELOG.md'])
def test_v300_product_release_documentation(name):
    text = (ROOT / name).read_text(encoding='utf-8')
    for marker in ('v3.0.0', 'archive/v2.15.0-research-sealed', 'railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2', '54,683 B', '13.11', '103,904 B', '141,739 B', '0.40 ms', 'effective_config'):
        assert marker in text, (name, marker)
    assert '????' not in text


def test_v300_live_hero_dimensions_and_budget():
    path = ROOT / 'docs/assets/console_hero.png'
    with Image.open(path) as image:
        assert image.size == (1440, 900)
    assert path.stat().st_size < 150_000
