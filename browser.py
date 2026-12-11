"""curl로 로컬 ChromeDriver를 호출합니다. 비밀번호는 표준 입력으로만 전달합니다."""
import base64
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from config import origin
from console_text import console_text, print_application_version

ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
USER = 'input[autocomplete="username"],input[name="username"],input[name="user"],input#username,input[type="email"],input[type="text"]'
WALL_PANELS = "[data-testid*='panel content' i], [data-testid*='panel-content' i], [class*='panel-content']"
WALL_WAIT_FAILURES = {
    "route": "Wall 대시보드 주소가 일치하지 않습니다. 대시보드 UID와 계정 권한을 확인합니다.",
    "loading": "Wall 패널 로딩 시간 초과. 대시보드의 데이터 조회 상태를 확인합니다.",
    "content": "Wall 대시보드는 열렸지만 화면에 렌더링된 패널을 찾지 못했습니다.",
}
TERMINAL_FONT_SIZE = round(16 * 1.2)  # Cockpit의 기본 글자 크기는 16px이며 설정은 정수 단위입니다.
SOFTWARE_OPENGL = ("--use-gl=angle", "--use-angle=swiftshader")
WEBGL2_AVAILABLE = """
const context = document.createElement('canvas').getContext('webgl2');
context?.getExtension('WEBGL_lose_context')?.loseContext();
return !!context;
"""
DEFAULTS = {
    "cockpit": {"user": "#login-user-input", "password": "#login-password-input", "submit": "#login-button",
                # ABLESTACK 메뉴는 초기 안내 문단을 실제 상태 요약으로 바꾼 뒤 캡처합니다.
                "ready": "#system_information_os_text:not(:empty), #main-ribbon-description:not(:empty):not(:has(> p))",
                "login_error": "#login-error-message"},
    "glue": {"ready": "cd-overview-health-card, cd-overview-storage-card, cd-health, cd-dashboard-v3 cds-tile, cd-dashboard-v3 .card, cd-overview cds-tile, cd-dashboard .card, cd-dashboard-v3 .cds--tile, cd-overview .cds--tile, cd-dashboard .cds--tile"},
    "mold": {"ready": ".capacity-dashboard .ant-statistic, .capacity-dashboard .ant-progress, .dashboard-card"},
    "wall": {"ready": WALL_PANELS,
             "busy": "[class*='panel-loading-bar-container'] > *, [data-testid*='dashboard loading' i], "
                     "[data-testid*='panel loading' i], [aria-busy='true']:is(section, [data-viz-panel-key])"},
}
COMMON = {"user": USER, "password": 'input[type="password"]',
          "submit": 'button[type="submit"],input[type="submit"],button.login-button',
          "domain": 'input[name="domain"],input[id*="domain" i]',
          "busy": '[aria-busy="true"],.ant-spin-spinning,.pf-v5-c-spinner,.pf-v6-c-spinner',
          "login_error": "", "authenticated": ""}

CONNECTION_ERRORS = {
    "ERR_CONNECTION_REFUSED", "ERR_CONNECTION_RESET", "ERR_CONNECTION_TIMED_OUT",
    "ERR_NAME_NOT_RESOLVED", "ERR_ADDRESS_UNREACHABLE", "ERR_INTERNET_DISCONNECTED",
    "ERR_SSL_PROTOCOL_ERROR", "ERR_TIMED_OUT",
}

VISIBLE = """
function visible(el) {
  const r = el.getBoundingClientRect(), css = getComputedStyle(el);
  return r.width > 0 && r.height > 0 && css.visibility === 'visible' &&
    (!el.checkVisibility || el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}));
}
function onScreen(el) {
  const r = el.getBoundingClientRect();
  return visible(el) && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight;
}
function find(css, test = visible) {
  return css ? Array.from(document.querySelectorAll(css)).find(test) || null : null;
}
"""
FORM = VISIBLE + """
return find(arguments[0]);
"""
READY = VISIBLE + """
const [marker, text, busy, password] = arguments;
return document.readyState === 'complete' && !find(password) && !find(busy) &&
  !!find(marker, onScreen) && (!text || document.body.innerText.includes(text));
"""
WALL_READY = VISIBLE + r"""
const [marker, text, busy, custom] = arguments;
if (document.readyState === 'loading' || find(busy, onScreen)) return 'loading';
const loadingText = /^(?:(?:panel |dashboard )?loading(?: plugin panel)?|(?:패널 |대시보드 )?(?:로딩 중|불러오는 중))[\s.…]*$/i;
const visual = 'canvas, svg[role="img"], img, table, [role="table"], [role="grid"]';
let loadingPanel = false;
const panel = find(marker, el => {
  if (!onScreen(el)) return false;
  if (custom) return true;
  const content = (el.innerText || '').trim();
  if (loadingText.test(content)) {
    loadingPanel = true;
    return false;
  }
  return content || Array.from(el.querySelectorAll(visual)).some(onScreen);
});
if (panel && (!text || document.body.innerText.includes(text))) return 'ready';
return loadingPanel ? 'loading' : 'content';
"""
TRAFFIC_ELEMENTS = VISIBLE + """
const trafficTypes = /^(guest|management|public|storage)$/i;
const trafficName = (el) => (el.textContent || '').trim().toLowerCase();
function trafficPanel() {
  return find('[role="tabpanel"][id$="-panel-traffic.types"]:not([aria-hidden="true"])');
}
function trafficPicker(panel) {
  return Array.from(panel.querySelectorAll('select.traffic-type-select, select#zone-traffic-type')).find(visible);
}
function trafficTabs(panel) {
  return Array.from(panel.querySelectorAll('[role="tab"]')).filter(tab => visible(tab) && trafficTypes.test(trafficName(tab)));
}
function trafficLoading(panel) {
  return Array.from(panel.querySelectorAll('.ant-spin-spinning, [aria-busy="true"]')).some(visible);
}
function selectedTrafficPanel(type) {
  const panel = trafficPanel();
  if (!panel) return null;
  const picker = trafficPicker(panel);
  if (picker) {
    const query = new URLSearchParams(location.hash.split('?')[1]);
    const current = query.get('traffic') || picker.options[0]?.value;
    return picker.value.toLowerCase() === type && current?.toLowerCase() === type ? panel : null;
  }
  const tab = trafficTabs(panel).find(el => trafficName(el) === type && el.getAttribute('aria-selected') === 'true');
  const body = tab && document.getElementById(tab.getAttribute('aria-controls'));
  return body && panel.contains(body) && visible(body) ? body : null;
}
"""
FIND_TRAFFIC_TYPES = TRAFFIC_ELEMENTS + """
const panel = trafficPanel();
if (!panel || trafficLoading(panel)) return null;
const picker = trafficPicker(panel);
if (picker) {
  return {types: Array.from(picker.options).filter(el => !el.disabled && trafficTypes.test(el.value))
    .map(el => el.value.toLowerCase())};
}
const tabs = trafficTabs(panel);
if (tabs.length || Array.from(panel.querySelectorAll('.ant-empty')).some(visible)) {
  return {types: tabs.filter(el => el.getAttribute('aria-disabled') !== 'true').map(trafficName)};
}
return null;
"""
SELECT_TRAFFIC = TRAFFIC_ELEMENTS + """
const [traffic] = arguments;
const panel = trafficPanel();
if (!panel || trafficLoading(panel)) return null;
const type = traffic.toLowerCase();
if (selectedTrafficPanel(type)) return 'selected';
const picker = trafficPicker(panel);
if (picker) {
  const option = Array.from(picker.options).find(el => !el.disabled && el.value.toLowerCase() === type);
  if (!option) return 'missing';
  picker.value = option.value;
  picker.dispatchEvent(new Event('change', {bubbles: true}));
  return 'selecting';
}
const tabs = trafficTabs(panel);
const tab = tabs.find(el => trafficName(el) === type && el.getAttribute('aria-disabled') !== 'true');
if (!tab) return tabs.length || panel.querySelector('.ant-empty') ? 'missing' : null;
tab.click();
return 'selecting';
"""
LIST_ELEMENTS = TRAFFIC_ELEMENTS + """
const [kind, , traffic, trafficTable = 0] = arguments;
const controls = {
  mold: {
    pager: '.ant-pagination',
    active: '.ant-pagination-item-active, [aria-current="page"]',
    next: '.ant-pagination-next',
    rows: '.ant-table [data-row-key], .ant-table-tbody > tr:not(.ant-table-placeholder):not(.ant-table-measure-row)'
  },
  glue: {
    pager: 'cd-table-pagination nav.pagination, cds-pagination .cds--pagination, ibm-pagination .cds--pagination, .datatable-pager',
    active: '.pagination__page_input, .cds--select__page-number :is(select, input), .pages.active, .pages .active',
    next: '.pagination__btn_next, .cds--pagination__button--forward, [aria-label="go to next page" i]',
    rows: '.datatable-body .datatable-body-row, tbody > tr:not(:has(td.no-data))'
  }
}[kind];
const overlay = '.ant-modal, .ant-drawer, .modal, [role="dialog"]';
const available = el => visible(el) && !el.closest(overlay);
const trafficContent = traffic && selectedTrafficPanel(traffic.toLowerCase());
const grids = Array.from(trafficContent?.querySelectorAll('.ant-table-wrapper') || [])
  .filter(el => available(el) && !el.parentElement.closest('.ant-table-wrapper'));
const trafficGrid = grids[trafficTable];
const nextGrid = grids[trafficTable + 1];
const before = (left, right) => Boolean(left.compareDocumentPosition(right) & Node.DOCUMENT_POSITION_FOLLOWING);
const trafficPager = trafficGrid && Array.from(trafficContent.querySelectorAll(controls.pager)).find(el =>
  available(el) && (trafficGrid.contains(el) || (before(trafficGrid, el) && (!nextGrid || before(el, nextGrid)))));
const moldPager = kind === 'mold' && find(`.layout-content ${controls.pager}`, available);
const pager = traffic ? trafficPager : moldPager || find(controls.pager, available);
const moldList = kind === 'mold' && pager?.closest('.workspace-list, .row-element:has(.list-view-table-wrapper)');
const glueTable = 'ngx-datatable, cds-table-container, cd-table';
const table = traffic ? trafficGrid : moldList || pager?.closest(glueTable) || (kind === 'glue' && find(glueTable, available)) || document;
const listRows = () => Array.from(table?.querySelectorAll(controls.rows) || []).filter(available);
"""
TRAFFIC_TABLE_READY = LIST_ELEMENTS + """
return !!trafficGrid && !trafficLoading(trafficContent);
"""
PHYSICAL_NETWORK_LINKS = LIST_ELEMENTS + r"""
const networks = new Map();
for (const row of listRows()) {
  for (const link of row.querySelectorAll('a[href]')) {
    const url = new URL(link.href, location.href);
    const id = /^#\/physicalnetwork\/([a-zA-Z0-9_-]+)(?:\?|$)/.exec(url.hash)?.[1];
    if (id && url.origin === location.origin && url.pathname === location.pathname && !networks.has(id)) {
      networks.set(id, (link.textContent || '').trim());
    }
  }
}
return Array.from(networks);
"""
LIST_PAGINATION = LIST_ELEMENTS + """
const advanceFrom = arguments[1];
if (!pager) return null;

const next = pager.querySelector(controls.next);
const disabled = '.ant-pagination-disabled, .disabled, [disabled], [aria-disabled="true"]';
const hasNext = !!(next && !next.closest(disabled) &&
  !next.querySelector('button:disabled, button[aria-disabled="true"]'));
const active = pager.querySelector(controls.active);
const page = active ? Number(active.value || active.innerText.trim()) : hasNext ? null : 1;
if (advanceFrom !== null) {
  if (page !== advanceFrom || !hasNext) return false;
  next.click();
  return true;
}

const rows = listRows().map(row => row.dataset.rowKey || row.textContent.trim());
return {page, hasNext, rows};
"""
LIST_SCREENSHOT_LAYOUT = LIST_ELEMENTS + """
const [, key] = arguments;
const state = window[key] = {elements: new Map(), windowScroll: [scrollX, scrollY]};
const hiddenPager = !pager && kind === 'glue'
  ? Array.from(table.querySelectorAll('cd-table-pagination[hidden]')).find(el => available(el.parentElement)) : null;
if (hiddenPager) {
  state.hiddenPager = [hiddenPager, hiddenPager.getAttribute('hidden')];
  hiddenPager.removeAttribute('hidden');
}
const rows = listRows();
if (trafficGrid && !rows.length) {
  const empty = Array.from(trafficGrid.querySelectorAll('.ant-table-placeholder')).find(available);
  if (empty) rows.push(empty);
}
const first = rows[0], last = rows.at(-1);
const workspaceScroller = kind === 'mold' && first?.closest('.workspace-table .ant-table-content, .workspace-table .ant-table-body');
const workbench = kind === 'mold' ? first?.closest('.global-workbench .layout-content') : null;
const diploList = !workspaceScroller && workbench?.contains(pager) && first.closest('.list-view-table-wrapper');
const trafficViewport = trafficGrid?.closest('.workspace-tabset > .ant-tabs-content-holder, .workspace-panel, .layout-content');
const trafficScroller = trafficViewport && /^(auto|scroll|overlay)$/.test(getComputedStyle(trafficViewport).overflowY)
  ? trafficViewport : workbench;
const scrollingTable = diploList || (trafficGrid && trafficScroller && !workspaceScroller && trafficGrid);
const listScroller = workspaceScroller || (scrollingTable && (traffic ? trafficScroller : workbench));
const grid = first?.closest(kind === 'mold' ? '.ant-table' : 'ngx-datatable') ||
  first?.closest('table, [role="table"], [role="grid"]');
const tableRoot = kind === 'mold' ? grid?.closest('.ant-table-wrapper') || grid : grid;
const heading = 'thead, .ant-table-header, datatable-header, .datatable-header, [role="row"]:has([role="columnheader"])';
const headers = Array.from(tableRoot?.querySelectorAll(heading) || [])
  .filter(el => available(el) && !el.closest('[aria-hidden="true"]'));
const header = headers.find(el => Array.from(el.querySelectorAll('th, [role="columnheader"]'))
  .some(cell => available(cell) && cell.textContent.trim())) || headers.find(el => el.textContent.trim()) || headers[0];
const footer = pager || hiddenPager?.querySelector('nav.pagination');
const count = kind === 'mold' ? footer?.querySelector('.ant-pagination-total-text') :
  Array.from(table.querySelectorAll('.page-count')).find(available);
const active = footer?.querySelector(controls.active);
const buttons = footer?.querySelectorAll('button, input, select, .ant-pagination-options-size-changer, .ant-pagination-options-quick-jumper');
const pagination = [...new Set([footer, ...Array.from(footer?.children || []), ...Array.from(buttons || []), count, active])]
  .filter(el => el && available(el));
const pageControls = pagination.filter(el => el !== footer);
const bottomMarks = [last, ...pagination].filter(Boolean);
const marks = [header, first, ...bottomMarks].filter(Boolean);

const ancestors = new Map();
const root = document.documentElement;
const depth = el => el.parentElement ? 1 + depth(el.parentElement) : 0;
const clippingOverflow = /^(auto|scroll|hidden|clip|overlay)$/;
const clips = el => clippingOverflow.test(getComputedStyle(el).overflowY);
function remember(el) {
  if (!state.elements.has(el)) state.elements.set(el, [el.getAttribute('style'), el.scrollLeft, el.scrollTop]);
}
function rememberAncestors() {
  ancestors.clear();
  for (const mark of marks) {
    for (let el = mark.parentElement; el && el !== root; el = el.parentElement) {
      if (el === document.scrollingElement) continue;
      if (!ancestors.has(el)) ancestors.set(el, []);
      ancestors.get(el).push(mark);
    }
  }
  for (const el of new Set([root, ...marks, ...ancestors.keys()])) remember(el);
}
rememberAncestors();
const viewportTop = el => el.getBoundingClientRect().top + el.clientTop;
const set = (el, name, value) => el.style.setProperty(name, value, 'important');
// 페이지 컨트롤을 표 뒤의 원래 위치로 되돌려 마지막 행 위에 뜨지 않도록 합니다.
if (!listScroller) {
  for (const el of new Set([...pagination, ...ancestors.keys()])) {
    if (last && el.contains(last)) continue;
    if (!pagination.some(mark => el.contains(mark))) continue;
    if (/^(absolute|fixed|sticky)$/.test(getComputedStyle(el).position)) {
      set(el, 'position', 'relative');
      set(el, 'inset', 'auto');
    }
  }
}

function resetListScroll() {
  window.scrollTo({top: 0, behavior: 'instant'});
  for (const el of ancestors.keys()) {
    if (el.scrollTop) el.scrollTo({top: 0, behavior: 'instant'});
  }
}

function expandScrollAreas() {
  if (listScroller) {
    resetListScroll();
    set(listScroller, 'overflow-anchor', 'none');
    return;
  }
  // 다른 레이아웃은 표 안쪽에서부터 높이 제한을 풀고 브라우저 창에서 스크롤합니다.
  set(root, 'overflow-y', 'auto');
  window.scrollTo({top: 0, behavior: 'instant'});
  for (const [el, contents] of Array.from(ancestors).sort(([a], [b]) => depth(b) - depth(a))) {
    if (getComputedStyle(el).position === 'fixed') set(el, 'position', 'absolute');
    el.scrollTo({top: 0, behavior: 'instant'});
    if (!clips(el)) continue;
    const top = viewportTop(el);
    const needed = Math.max(el.scrollHeight, ...contents.map(mark => mark.getBoundingClientRect().bottom - top));
    if (needed <= el.clientHeight + 1) continue;
    const height = Math.ceil(needed + el.offsetHeight - el.clientHeight) + 'px';
    set(el, 'box-sizing', 'border-box');
    set(el, 'height', height);
    set(el, 'min-height', height);
    set(el, 'max-height', 'none');
    set(el, 'flex-shrink', '0');
  }
}
expandScrollAreas();

const listBottom = () => Math.max(0, ...bottomMarks.map(el => el.getBoundingClientRect().bottom + scrollY));
function allowRowScroll() {
  const bottom = listBottom();
  const lastTop = last ? last.getBoundingClientRect().top + scrollY : bottom;
  const scrollHeight = Math.ceil(Math.max(bottom + 12, lastTop + innerHeight));
  if (state.space || (document.scrollingElement?.scrollHeight || 0) >= scrollHeight) return;
  // 마지막 구간도 첫 미캡처 행부터 스크롤할 수 있도록 아래쪽 스크롤 공간을 확보합니다.
  const space = document.createElement('div');
  space.style.cssText = 'position:absolute;top:0;left:0;width:1px;height:1px;visibility:hidden;pointer-events:none';
  document.body.append(space);
  space.style.top = (scrollHeight - space.getBoundingClientRect().top - scrollY) + 'px';
  state.space = space;
}

function inViewport(el) {
  if (!onScreen(el)) return false;
  const rect = el.getBoundingClientRect();
  if (rect.top < -1 || rect.bottom > innerHeight + 1) return false;
  for (let parent = el.parentElement; parent && parent !== root; parent = parent.parentElement) {
    if (!ancestors.has(parent) || !clips(parent)) continue;
    const top = viewportTop(parent);
    if (rect.top < top - 1 || rect.bottom > top + parent.clientHeight + 1) return false;
  }
  return true;
}

function uncovered(el) {
  const rect = el.getBoundingClientRect();
  const x = (Math.max(0, rect.left) + Math.min(innerWidth, rect.right)) / 2;
  const hit = document.elementFromPoint(x, (rect.top + rect.bottom) / 2);
  return !!hit && (el.contains(hit) || hit.contains(el));
}

function fitsWidth(el) {
  const rect = el.getBoundingClientRect();
  if (rect.left < -1 || rect.right > innerWidth + 1) return false;
  for (let parent = el.parentElement; parent && parent !== root; parent = parent.parentElement) {
    if (!ancestors.has(parent) || !clippingOverflow.test(getComputedStyle(parent).overflowX)) continue;
    const left = parent.getBoundingClientRect().left + parent.clientLeft;
    if (rect.left < left - 1 || rect.right > left + parent.clientWidth + 1) return false;
  }
  return true;
}

function visibleTableTop() {
  let top = 0;
  for (let el = header.parentElement; el && el !== root; el = el.parentElement) {
    if (ancestors.has(el) && clips(el)) top = Math.max(top, viewportTop(el));
  }
  const rect = header.getBoundingClientRect();
  const left = Math.max(0, rect.left), right = Math.min(innerWidth, rect.right);
  const samples = [0.25, 0.5, 0.75].map(fraction => left + (right - left) * fraction);
  // 앱 메뉴와 목록 도구 모음이 각각 고정되어 있을 수 있으므로 다음 띠까지 확인합니다.
  while (top + 1 < innerHeight / 2) {
    const y = top + 1;
    let edge = top;
    for (const x of samples) {
      for (let el = document.elementFromPoint(x, y); el && !tableRoot.contains(el); el = el.parentElement) {
        const box = el.getBoundingClientRect();
        if (/^(fixed|sticky)$/.test(getComputedStyle(el).position) && box.top <= y &&
            box.bottom > y && box.bottom < innerHeight / 2) {
          edge = Math.max(edge, box.bottom);
        }
      }
    }
    if (edge === top) break;
    top = edge;
  }
  return top;
}

const background = header && [header, grid, ...ancestors.keys()].map(el => getComputedStyle(el).backgroundColor)
  .find(color => color !== 'transparent' && color !== 'rgba(0, 0, 0, 0)');
const headerStyle = header && state.elements.get(header)[0];
const scrollToRow = top => window.scrollTo({top: Math.floor(top), behavior: 'instant'});

function bottomVisible() {
  if (!bottomMarks.every(inViewport) || !pageControls.every(el => fitsWidth(el) && uncovered(el))) return false;
  if (!last) return true;
  const bounds = last.getBoundingClientRect();
  return uncovered(last) && (!header || bounds.top >= header.getBoundingClientRect().bottom - 1) &&
    paginationBelowRows();
}

function paginationBelowRows() {
  if (!last) return true;
  const listBottom = workspaceScroller ? viewportTop(workspaceScroller) + workspaceScroller.clientHeight : Infinity;
  const end = Math.min(listBottom, last.getBoundingClientRect().bottom);
  return pagination.every(el => el.getBoundingClientRect().top >= end - 1);
}

function reflowPagination() {
  const anchor = (workspaceScroller && workspaceScroller.closest('.workspace-table')) || diploList ||
    grid?.closest('.ant-table-wrapper, cds-table-container, cd-table') || grid;
  if (!anchor?.parentElement || !footer || state.footerPositions) return false;

  // 폭이 좁거나 표를 덮는 컨트롤은 실제 요소를 표 바로 아래에 배치하고 줄바꿈을 허용합니다.
  const paginationElements = count && !footer.contains(count) ? [count, footer] : [footer];
  state.footerPositions = paginationElements.map(el => [el, el.parentNode, el.nextSibling]);
  anchor.after(...paginationElements);
  for (const el of paginationElements) {
    set(el, 'position', 'relative');
    set(el, 'inset', 'auto');
    set(el, 'transform', 'none');
    set(el, 'margin', '8px 0 0');
    set(el, 'max-width', '100%');
  }
  set(footer, 'display', 'flex');
  set(footer, 'flex-wrap', 'wrap');
  set(footer, 'width', 'auto');
  set(footer, 'min-width', '0');
  set(footer, 'height', 'auto');
  set(footer, 'max-height', 'none');
  set(footer, 'overflow', 'visible');
  set(footer, 'align-items', 'center');
  set(footer, 'gap', '4px 8px');
  for (const el of pageControls) {
    if (!last || el.getBoundingClientRect().top >= last.getBoundingClientRect().bottom - 1) continue;
    set(el, 'inset', 'auto');
    set(el, 'transform', 'none');
    set(el, 'translate', 'none');
    set(el, 'margin-top', '0');
  }
  state.space?.remove();
  state.space = null;
  rememberAncestors();
  expandScrollAreas();
  return true;
}

function floatingHeaderTop() {
  const toolbar = workbench?.querySelector('.breadcrumb-card');
  const fixed = toolbar?.closest('.ant-affix') || toolbar;
  const top = viewportTop(listScroller);
  if (!fixed || !onScreen(fixed) || !/^(sticky|fixed)$/.test(getComputedStyle(fixed).position)) return top;
  return Math.max(top, fixed.getBoundingClientRect().bottom, toolbar.getBoundingClientRect().bottom);
}

function alignTopHeader() {
  // 이전 페이지가 남긴 본문 스크롤을 초기화하고 고정 검색 영역 아래에서 표를 시작합니다.
  resetListScroll();
  const overlap = Math.ceil(floatingHeaderTop() - header.getBoundingClientRect().top);
  if (overlap > 0) {
    const padding = parseFloat(getComputedStyle(scrollingTable).paddingTop);
    set(scrollingTable, 'padding-top', (padding + overlap) + 'px');
  }
}

function listRowTop() {
  const bounds = header.getBoundingClientRect();
  return scrollingTable ? floatingHeaderTop() + bounds.height : Math.max(viewportTop(listScroller), bounds.bottom);
}

function placeHeader(top) {
  const offset = top - header.getBoundingClientRect().top;
  if (!offset) return;
  if (getComputedStyle(header).position === 'static') set(header, 'position', 'relative');
  set(header, 'z-index', '5');
  set(header, 'background-color', background || getComputedStyle(document.body).backgroundColor);
  set(header, 'translate', `0 ${offset}px`);
}

function positionAtRow(row) {
  if (headerStyle === null) header.removeAttribute('style');
  else header.setAttribute('style', headerStyle);
  if (listScroller) {
    const rowTop = listScroller.scrollTop + row.getBoundingClientRect().top;
    const scrollBelowHeader = (belowHeader) => {
      const top = Math.max(0, Math.floor(rowTop - belowHeader));
      const extra = top - (listScroller.scrollHeight - listScroller.clientHeight);
      if (extra > 0) {
        // 마지막 구간에서 이미 캡처한 행이 다시 보이지 않도록 스크롤 공간을 확보합니다.
        if (!state.space) {
          state.space = document.createElement('div');
          state.space.style.cssText = 'flex:none;visibility:hidden;pointer-events:none';
          listScroller.append(state.space);
        }
        state.space.style.height = (state.space.offsetHeight + extra) + 'px';
      }
      listScroller.scrollTo({top, behavior: 'instant'});
    };
    const belowHeader = listRowTop();
    scrollBelowHeader(belowHeader);
    if (scrollingTable) {
      const aligned = listRowTop();
      if (Math.abs(aligned - belowHeader) > 1) scrollBelowHeader(aligned);
      placeHeader(Math.max(floatingHeaderTop(), header.getBoundingClientRect().top));
    }
    return;
  }
  allowRowScroll();

  const rowTop = row.getBoundingClientRect().top + scrollY;
  scrollToRow(rowTop);
  const top = visibleTableTop();
  const height = header.getBoundingClientRect().height;
  scrollToRow(rowTop - top - height);
  const alignedTop = visibleTableTop();
  if (alignedTop !== top) scrollToRow(rowTop - alignedTop - height);

  // 실제 열 제목은 너비와 내용을 유지하면서 캡처할 행 바로 위에 표시합니다.
  placeHeader(visibleTableTop());
}

const headerVisible = () => !!header && inViewport(header) && uncovered(header);
function rowVisible(row) {
  const top = header?.getBoundingClientRect().bottom || 0;
  const rect = row.getBoundingClientRect();
  return inViewport(row) && rect.top >= top - 1 && rect.bottom <= innerHeight && uncovered(row);
}

let firstRemaining;
let upperPaginationStyles = [];
function showTop() {
  if (scrollingTable && header) alignTopHeader();
  if (!paginationBelowRows() || !pageControls.every(fitsWidth)) reflowPagination();
  const bottom = listBottom();
  if (header && first && ((traffic && !headerVisible()) || (first === last && bottom > innerHeight))) positionAtRow(first);
  else if (!first && bottom > innerHeight) {
    allowRowScroll();
    scrollToRow(bottom - innerHeight + 12);
  }
  if (header && !headerVisible()) return 'top-header';
  if (!first) return bottomVisible() ? 'done' : 'bottom';
  if (bottomVisible() && rows.every(rowVisible)) return 'done';

  // 상단 증빙에는 한 화면에 온전히 들어가지 않는 페이지 컨트롤을 표시하지 않습니다.
  upperPaginationStyles = pagination.map(el => [el, el.getAttribute('style')]);
  for (const [el] of upperPaginationStyles) set(el, 'visibility', 'hidden');
  firstRemaining = rows.findIndex(row => !rowVisible(row));
  if (firstRemaining === 0) return 'first';
  if (firstRemaining === -1) firstRemaining = rows.length - 1;
  return 'more';
}

function positionBottom() {
  const preferred = rows[firstRemaining];
  positionAtRow(preferred);
  if (bottomVisible()) return;

  // 두 화면보다 긴 목록은 마지막 행과 페이지 컨트롤이 같이 들어오는 구간에서 시작합니다.
  let belowHeader;
  if (listScroller) {
    state.space?.remove();
    state.space = null;
    listScroller.scrollTo({top: listScroller.scrollHeight, behavior: 'instant'});
    belowHeader = listRowTop();
  } else {
    scrollToRow(Math.ceil(listBottom() - innerHeight + 12));
    belowHeader = visibleTableTop() + header.getBoundingClientRect().height;
  }
  const tail = rows.slice(firstRemaining).find(row => row.getBoundingClientRect().top >= belowHeader - 1);
  positionAtRow(tail || last);
}

function showBottom() {
  if (!header) return 'missing-header';
  for (const [el, style] of upperPaginationStyles) {
    if (style === null) el.removeAttribute('style');
    else el.setAttribute('style', style);
  }
  positionBottom();
  if (!bottomVisible() && reflowPagination()) positionBottom();
  if (!headerVisible()) return 'bottom-header';
  return bottomVisible() ? 'done' : 'bottom';
}
state.show = position => position === 'top' ? showTop() : showBottom();
"""
SHOW_LIST_SCREEN = """
return window[arguments[0]]?.show(arguments[1]);
"""
RESTORE_LIST_LAYOUT = """
const key = arguments[0], state = window[key];
if (!state) return;
delete window[key];
state.space?.remove();
for (const [el, parent, next] of (state.footerPositions || []).reverse()) {
  parent.insertBefore(el, next?.parentNode === parent ? next : null);
}
if (state.hiddenPager) {
  const [el, hidden] = state.hiddenPager;
  el.setAttribute('hidden', hidden);
}
for (const [el, [style]] of state.elements) {
  if (el.getAttribute('style') === style) continue;
  if (style !== null) el.setAttribute('style', style);
  else el.removeAttribute('style');
}
for (const [el, [, left, top]] of state.elements) {
  el.scrollTo({left, top, behavior: 'instant'});
}
window.scrollTo({left: state.windowScroll[0], top: state.windowScroll[1], behavior: 'instant'});
"""
FRAMES = VISIBLE + """
return Array.from(document.querySelectorAll(arguments[0])).filter(el => el.tagName === 'IFRAME' && onScreen(el));
"""
LOGIN_ERROR = VISIBLE + """
return !!find(arguments[0], el => visible(el) && !!el.innerText.trim());
"""
TERMINAL_MENU = VISIBLE + """
const expected = new URL(arguments[0]);
if (location.origin !== expected.origin) return false;
const link = find('a[href]', el => onScreen(el) && el.href === expected.href &&
  (!el.target || el.target === '_self') && !el.hasAttribute('download'));
if (!link) return false;
link.click();
return true;
"""
TERMINAL = r"""
const [url, action, value, inFrame] = arguments;
const expected = new URL(url);
try {
  const topLocation = window.top.location;
  if (window.origin !== expected.origin || topLocation.origin !== expected.origin ||
      topLocation.pathname.replace(/\/$/, '') !== expected.pathname.replace(/\/$/, '')) return null;
} catch (_) {
  return null;
}
if (inFrame && window === window.top) return null;

function onScreen(el) {
  const view = el.ownerDocument.defaultView, r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 &&
    r.left < view.innerWidth && r.top < view.innerHeight &&
    view.getComputedStyle(el).visibility === 'visible' &&
    (!el.checkVisibility || el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}));
}

function findTerminal(doc) {
  for (const terminal of doc.querySelectorAll('.xterm')) {
    if (!onScreen(terminal)) continue;
    const input = terminal.querySelector('textarea.xterm-helper-textarea:not(:disabled):not([readonly])');
    if (input) return {terminal, input};
  }
  for (const frame of doc.querySelectorAll('iframe')) {
    if (!onScreen(frame)) continue;
    const child = frame.contentDocument; // Cross-origin and sandboxed documents are inaccessible.
    if (child?.location?.origin !== expected.origin) continue;
    const found = findTerminal(child);
    if (found) return found;
  }
  return null;
}

function bufferRows(terminal) {
  // Cockpit mounts xterm under a React host node. Releases store it on the
  // component or in its state. Only read the public buffer of this widget.
  let mount = terminal.parentElement, key;
  while (mount && !(key = Object.keys(mount).find(key => /^__react(Fiber|InternalInstance)\$/.test(key)))) {
    mount = mount.parentElement;
  }
  if (!key) return [];
  for (let owner = mount[key]; owner; owner = owner.return) {
    const component = owner.stateNode;
    const xterm = component?.terminal || component?.state?.terminal;
    if (xterm?.element !== terminal) continue;
    const buffer = xterm.buffer?.active;
    if (!buffer) return [];
    const rows = [];
    for (let index = buffer.viewportY; index < buffer.viewportY + xterm.rows; index++) {
      const line = buffer.getLine(index);
      if (!line) break;
      const text = line.translateToString(!buffer.getLine(index + 1)?.isWrapped);
      if (line.isWrapped && rows.length) rows[rows.length - 1] += text;
      else rows.push(text);
    }
    return rows;
  }
  return [];
}

const found = findTerminal(document);
if (!found) {
  if (action !== 'ready' || !location.pathname.endsWith('/system/terminal.html')) return null;
  return document.body?.innerText.includes('WebGL2') ? 'webgl-unavailable' : 'waiting-widget';
}
const {terminal, input} = found;
let rows = bufferRows(terminal);
if (!rows.some(row => row.trim())) {
  rows = Array.from(terminal.querySelectorAll('.xterm-accessibility-tree > *, .xterm-rows > *'),
                    row => row.textContent);
}
const hasOutput = rows.some(row => row.trim());
if (action === 'ready') return hasOutput ? 'ready' : 'waiting-output';
if (action === 'status') {
  const prefix = 'ABLESTACK-' + value + ':';
  const row = rows.find(row => row.trim().startsWith(prefix));
  const status = row?.trim().slice(prefix.length);
  return /^\d+$/.test(status) ? status : null;
}
if (action !== 'input' || !hasOutput) return false;
const view = input.ownerDocument.defaultView;
input.focus();
const data = new view.DataTransfer();
data.setData('text/plain', value);
input.dispatchEvent(new view.ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true}));
input.dispatchEvent(new view.KeyboardEvent('keydown', {
  key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true
}));
return true;
"""

PACKAGE_COMMANDS = (
    "aspkg -qa | grep cloudstack",
    "aspkg -qa | grep ca-certificate",
)


class CaptureError(Exception):
    pass


class DriverError(Exception):
    pass


def check_origin(actual, expected):
    if origin(actual) != origin(expected):
        raise CaptureError("접속 주소가 변경되었습니다. 인증서와 실제 로그인 주소를 확인합니다.")
    return actual


class Driver:
    def __init__(self, base, timeout, browser_binary=None, browser_version=None):
        self.base = base
        self.timeout = timeout
        self.session = ""
        self.browser_binary = browser_binary
        self.browser_version = browser_version
        self.version_reported = False
        self.cockpit_software_renderer = None

    def request(self, method, path, body=None):
        args = ["curl", "--disable", "--silent", "--show-error", "--noproxy", "*",
                "--max-time", str(self.timeout + 8), "--header", "Content-Type: application/json",
                "--request", method]
        payload = None
        if body is not None:
            args.extend(["--data-binary", "@-"])
            payload = json.dumps(body).encode()
        result = subprocess.run(args + [self.base + path], input=payload, capture_output=True)
        if result.returncode:
            raise DriverError("ChromeDriver 통신 실패")
        try:
            reply = json.loads(result.stdout)["value"]
        except (ValueError, KeyError, TypeError):
            raise DriverError("ChromeDriver 응답 형식 오류") from None
        if isinstance(reply, dict) and "error" in reply:
            # 원래 메시지에는 사용자가 입력한 값 또는 사이트 내용이 포함될 수 있습니다.
            code = reply["error"]
            allowed = {"timeout", "stale element reference", "no such frame", "invalid selector",
                       "invalid session id", "session not created", "javascript error",
                       "element not interactable", "element click intercepted", "insecure certificate"}
            if path.endswith("/url") and method == "POST":
                match = re.search(r"\bnet::(ERR_[A-Z_]+)\b", str(reply.get("message", "")))
                if match and match[1] in CONNECTION_ERRORS:
                    raise CaptureError(f"접속 오류({match[1]}). 관리 PC에서 주소와 연결을 확인합니다.")
            raise DriverError(code if code in allowed else "브라우저 명령 실패")
        return reply

    def command(self, method, path, body=None):
        return self.request(method, "/session/" + self.session + path, body)

    def script(self, source, *args):
        return self.command("POST", "/execute/sync", {"script": source, "args": list(args)})

    def start_session(self, caps):
        info = self.request("POST", "/session", {"capabilities": {"alwaysMatch": caps}})
        if not isinstance(info, dict) or not info.get("sessionId"):
            raise DriverError("ChromeDriver 세션 응답 형식 오류")
        self.session = info["sessionId"]
        version = info.get("capabilities", {}).get("browserVersion")
        if self.browser_version is not None and version != self.browser_version:
            raise CaptureError("실제로 시작한 Chromium 버전이 다릅니다. CaptureReport RPM을 확인합니다.")

    def close_session(self):
        if self.session:
            self.command("DELETE", "")
            self.session = ""

    def select_cockpit_renderer(self, caps):
        self.cockpit_software_renderer = False
        if self.script(WEBGL2_AVAILABLE):
            return
        # Cockpit requires WebGL2 to mount xterm. Try Chromium's documented
        # software OpenGL driver before any site or login page is opened.
        self.close_session()
        args = caps["goog:chromeOptions"]["args"]
        args.extend(SOFTWARE_OPENGL)
        try:
            self.start_session(caps)
            self.cockpit_software_renderer = bool(self.script(WEBGL2_AVAILABLE))
        except DriverError:
            pass
        if not self.cockpit_software_renderer:
            self.close_session()
            del args[-len(SOFTWARE_OPENGL):]
            self.start_session(caps)

    @contextmanager
    def page(self, target):
        options = {"args": ["--headless", "--window-size=1920,1080", "--lang=ko-KR",
                            "--force-device-scale-factor=1", "--disable-dev-shm-usage"],
                   "prefs": {"intl.accept_languages": "ko-KR,ko,en", "credentials_enable_service": False,
                             "profile.password_manager_enabled": False}}
        binary = self.browser_binary or os.environ.get("CHROME_BIN") or next((shutil.which(name) for name in
                  ("chromium-browser", "chromium", "google-chrome-stable", "google-chrome") if shutil.which(name)), None)
        if binary:
            options["binary"] = os.path.abspath(binary)
        packaged_cube = self.browser_version is not None and target.get("kind") == "cockpit"
        if packaged_cube and self.cockpit_software_renderer:
            options["args"].extend(SOFTWARE_OPENGL)
        default_timeout = self.timeout
        self.timeout = target["timeout_seconds"]
        try:
            caps = {"browserName": "chrome", "goog:chromeOptions": options,
                    "acceptInsecureCerts": target.get("allow_untrusted_tls", False),
                    "pageLoadStrategy": "eager", "timeouts": {"pageLoad": self.timeout * 1000,
                                                              "script": self.timeout * 1000}}
            self.start_session(caps)
            if self.browser_version is not None and not self.version_reported:
                print(f"Chromium {self.browser_version}", flush=True)
                print_application_version()
                self.version_reported = True
            if packaged_cube and self.cockpit_software_renderer is None:
                self.select_cockpit_renderer(caps)
                if self.cockpit_software_renderer:
                    print(console_text("Cockpit 터미널에 소프트웨어 OpenGL 렌더러를 사용합니다.",
                                       "Using the software OpenGL renderer for the Cockpit terminal."), flush=True)
            yield
        finally:
            with suppress(DriverError):
                self.close_session()
            self.session = ""
            self.timeout = default_timeout

    def navigate(self, url):
        self.command("POST", "/url", {"url": url})

    def check_origin(self, url):
        return check_origin(self.command("GET", "/url"), url)

    def field(self, selector):
        return self.script(FORM, selector)

    def type_into(self, element, text):
        key = element[ELEMENT]
        self.command("POST", f"/element/{key}/clear", {})
        self.command("POST", f"/element/{key}/value", {"text": text})

    def click(self, element):
        self.command("POST", f"/element/{element[ELEMENT]}/click", {})

    def screenshot(self, clip=None):
        if clip is None:
            encoded = self.command("GET", "/screenshot")
        else:
            reply = self.command("POST", "/goog/cdp/execute", {
                "cmd": "Page.captureScreenshot",
                "params": {"format": "png", "captureBeyondViewport": True, "clip": {**clip, "scale": 1}},
            })
            encoded = reply.get("data") if isinstance(reply, dict) else None
        try:
            return base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise CaptureError("브라우저 PNG 응답을 읽을 수 없습니다.") from None

    def frame_script(self, selector, source, *args):
        for frame in self.script(FRAMES, selector):
            try:
                self.command("POST", "/frame", {"id": frame})
                result = self.script(source, *args)
                if result:
                    return result
            finally:
                self.command("POST", "/frame", {"id": None})
        return None


def target_route_ready(driver, target):
    actual = driver.check_origin(target["url"])
    parts = urlsplit(actual)
    route = target.get("route")
    if route:
        kind, value = route
        if kind == "path":
            return parts.path.rstrip("/") == value
        if kind in {"fragment", "traffic"}:
            path, _, query = parts.fragment.partition("?")
            return path.rstrip("/") == value and (kind == "fragment" or parse_qs(query).get("tab") == ["traffic.types"])
        return (parts.path + "/").startswith(f"/d/{value}/")
    expected = target.get("expected_route", "")
    return not expected or expected in parts.path + ("#" + parts.fragment if parts.fragment else "")


def ready_for_capture(driver, target, css):
    if not target_route_ready(driver, target):
        return False
    if driver.field(css["password"]) or driver.field(css["busy"]):
        return False
    args = (css["ready"], target.get("ready_text", ""), css["busy"], css["password"])
    if "frame" not in css and driver.script(READY, *args):
        return True
    # Cockpit은 페이지를 iframe에서 표시합니다. 자격 증명은 상위 로그인 창에만 입력합니다.
    return target["kind"] == "cockpit" and driver.frame_script(css.get("frame", "iframe"), READY, *args)


@contextmanager
def local_driver_permissions():
    if sys.platform != "linux" or os.geteuid() != 0:
        yield {}
        return

    import pwd

    error = "캡처용 시스템 계정을 사용할 수 없습니다. Rocky Linux RPM 설치를 확인합니다."
    try:
        account = pwd.getpwnam("ablestack-capture")
    except KeyError:
        raise CaptureError(error) from None
    if account.pw_uid == 0 or account.pw_gid == 0 or os.path.basename(account.pw_shell) != "nologin":
        raise CaptureError(error)

    # ChromeDriver and Chromium share a private home outside the caller's workspace.
    with TemporaryDirectory(prefix="capture-browser-", dir="/tmp") as home:
        os.chown(home, account.pw_uid, account.pw_gid)
        # Keep the browser's locale and network settings without passing account secrets.
        inherited = {"path", "lang", "tz", "http_proxy", "https_proxy", "all_proxy",
                     "no_proxy", "ssl_cert_file", "ssl_cert_dir"}
        env = {key: value for key, value in os.environ.items()
               if key.lower() in inherited or key.startswith("LC_")}
        env.update(HOME=home, TMPDIR=home, XDG_RUNTIME_DIR=home,
                   USER=account.pw_name, LOGNAME=account.pw_name)
        yield {"user": account.pw_uid, "group": account.pw_gid, "extra_groups": [],
               "cwd": home, "env": env, "umask": 0o077, "start_new_session": True,
               "stdin": subprocess.DEVNULL}


@contextmanager
def local_driver(timeout):
    app = Path(__file__).resolve().parent
    expected = browser_binary = None
    if (app / "rocky-target").is_file():
        bundle = app / "browser"
        expected = (bundle / "version").read_text(encoding="ascii").strip()
        browser_binary = bundle / "chrome-headless-shell-linux64" / "chrome-headless-shell"
        binary = bundle / "chromedriver-linux64" / "chromedriver"
    else:
        binary = shutil.which(os.environ.get("CHROMEDRIVER", "chromedriver"))
    if not shutil.which("curl") or not binary:
        raise CaptureError("관리 PC에 curl과 ChromeDriver를 설치하거나 CHROMEDRIVER 경로를 지정합니다.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    prefix = "/capture-" + uuid4().hex
    driver = Driver(f"http://127.0.0.1:{port}{prefix}", timeout, browser_binary, expected)
    command = [os.path.abspath(binary), f"--port={port}", f"--url-base={prefix}"]
    with local_driver_permissions() as permissions:
        if expected is not None:
            try:
                version = subprocess.run([binary, "--version"], capture_output=True, text=True,
                                         timeout=10, check=True, **permissions).stdout
                found = re.search(r"\b\d+\.\d+\.\d+\.\d+\b", version)
            except (OSError, subprocess.SubprocessError, UnicodeError):
                found = None
            if found is None or found[0] != expected:
                raise CaptureError("내장 ChromeDriver 버전을 확인할 수 없습니다. RPM 설치를 확인합니다.")
            print(f"ChromeDriver {expected}", flush=True)
        with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **permissions) as process:
            yield from driver_process(driver, process)


def driver_process(driver, process):
    try:
        end = time.monotonic() + 12
        while time.monotonic() < end and process.poll() is None:
            try:
                if driver.request("GET", "/status").get("ready"):
                    break
            except DriverError:
                pass
            time.sleep(0.15)
        else:
            raise CaptureError("로컬 ChromeDriver 시작에 실패했습니다. 실행 파일과 버전을 확인합니다.")
        yield driver
    finally:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()


def wait_for(check, timeout, failure):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = check()
            if value:
                return value
        except DriverError as exc:
            if str(exc) not in {"stale element reference", "no such frame"}:
                raise
        time.sleep(0.35)
    raise CaptureError(failure() if callable(failure) else failure)


def authenticate(driver, target, username, password):
    css = {**COMMON, **DEFAULTS[target["kind"]], **target["selectors"]}
    driver.navigate(target["login_url"])

    def login_field():
        driver.check_origin(target["login_url"])
        return driver.field(css["user"])

    field = wait_for(login_field, driver.timeout, "로그인 입력란을 찾지 못했습니다. 로그인 URL과 user 선택자를 확인합니다.")
    driver.type_into(field, username)
    if target.get("domain"):
        domain = wait_for(lambda: driver.field(css["domain"]), driver.timeout, "Mold 도메인 입력란을 확인합니다.")
        driver.type_into(domain, target["domain"])
    secret = wait_for(lambda: driver.field(css["password"]), driver.timeout, "비밀번호 입력란을 확인합니다.")
    driver.check_origin(target["login_url"])
    driver.type_into(secret, password)
    submit = wait_for(lambda: driver.field(css["submit"]), driver.timeout, "로그인 버튼 선택자를 확인합니다.")
    driver.check_origin(target["login_url"])
    driver.click(submit)

    def signed_in():
        driver.check_origin(target["url"])
        if driver.script(LOGIN_ERROR, css["login_error"]):
            raise CaptureError("인증 실패. 계정, 비밀번호, 도메인을 확인합니다.")
        if driver.field(css["password"]):
            return False
        if css["authenticated"]:
            return driver.field(css["authenticated"])
        # 제출 중 입력란을 숨기는 화면도 DOM에는 비밀번호 필드를 유지합니다.
        return driver.script("return !document.querySelector(arguments[0]);", css["password"])

    wait_for(signed_in, driver.timeout, "로그인 시간 초과. 계정, 도메인, 추가 인증 여부를 확인합니다.")


def inventory_command(alias, token):
    commands = [
        "printf '\\n$ uname -r\\n'; uname -r || exit \"$?\"",
        "command -v aspkg >/dev/null || { printf 'aspkg not found\\n'; exit 127; }",
    ]
    for query in PACKAGE_COMMANDS:
        commands.append(
            f"printf '\\n$ %s\\n' {shlex.quote(query)}; {query}; "
            'status=("${PIPESTATUS[@]}"); '
            'if (( status[0] != 0 || status[1] > 1 )); then exit 1; fi; '
            "if (( status[1] == 1 )); then printf '(no matching packages)\\n'; fi"
        )
    commands.append(
        "printf '\\n$ java --version\\n'; "
        "if command -v java >/dev/null; then java --version || printf '(Java version unavailable)\\n'; "
        "else printf '(java not found in PATH)\\n'; fi"
    )
    command = "bash -lc " + shlex.quote("; ".join(commands))
    if alias:
        command = (
            f"printf '$ ssh %s\\n' {shlex.quote(alias)}; "
            f"ssh -T -o BatchMode=yes -o ConnectTimeout=10 {shlex.quote(alias)} "
            + shlex.quote(command)
        )
    return (
        "printf '\\033[2J\\033[H'; " + command
        # xterm은 숨김 속성의 텍스트도 버퍼에 보존하므로 출력 완료를 화면에 표시하지 않고 검사할 수 있습니다.
        + f"; printf '\\n\\033[8m%s%s:%s\\033[0m\\n' 'ABLESTACK-' '{token}' \"$?\""
    )


def open_terminal_menu(driver, url):
    overview = urlsplit(url)._replace(path="/system", query="", fragment="").geturl()
    driver.navigate(overview)
    driver.check_origin(url)
    try:
        return wait_for(lambda: driver.script(TERMINAL_MENU, url), min(driver.timeout, 2),
                        "Cockpit 터미널 메뉴를 찾지 못했습니다.")
    except CaptureError:
        driver.check_origin(url)
        return False


def run_terminal(driver, target):
    url = target["url"]
    use_frame = False

    def terminal(action, value=None):
        nonlocal use_frame
        if not target_route_ready(driver, target):
            return "waiting-route" if action == "ready" else None
        args = (url, action, value)
        if action != "ready":
            if use_frame:
                return driver.frame_script("iframe", TERMINAL, *args, True)
            return driver.script(TERMINAL, *args, False)
        shell_state = driver.script(TERMINAL, *args, False)
        if shell_state == "ready":
            use_frame = False
            return shell_state
        frame_state = driver.frame_script("iframe", TERMINAL, *args, True)
        use_frame = frame_state == "ready"
        return frame_state if use_frame else shell_state or frame_state

    state = None

    def ready():
        nonlocal state
        state = terminal("ready")
        if state == "webgl-unavailable":
            raise CaptureError(readiness_failure())
        return state == "ready"

    def readiness_failure():
        if state == "waiting-route":
            return "Cockpit 터미널 주소를 열지 못했습니다. 로그인 세션과 터미널 메뉴를 확인합니다."
        if state == "webgl-unavailable":
            return "Cockpit 터미널에 필요한 WebGL2를 캡처 브라우저에서 초기화하지 못했습니다."
        if state == "waiting-widget":
            return "Cockpit 터미널 페이지는 열렸으나 입력 영역이 렌더링되지 않았습니다."
        if state == "waiting-output":
            return "Cockpit 터미널은 열렸으나 초기 셸 출력을 읽지 못했습니다."
        return "Cockpit 터미널 입력 영역을 찾지 못했습니다. Cube에서 터미널 메뉴가 열리는지 확인합니다."

    def ready_before_retry():
        try:
            return wait_for(ready, min(driver.timeout, 5), readiness_failure)
        except CaptureError:
            if state == "webgl-unavailable":
                raise
            driver.check_origin(url)
            return False

    driver.check_origin(url)
    driver.script("localStorage.setItem('terminal:font-size', String(arguments[0]));", TERMINAL_FONT_SIZE)
    # Direct navigation starts a fresh terminal and matches the working older releases.
    driver.navigate(url)
    if not ready_before_retry() and not (open_terminal_menu(driver, url) and ready_before_retry()):
        # Allow the full configured wait on a fresh load when quick attempts fail.
        driver.navigate(url)
        wait_for(ready, driver.timeout, readiness_failure)
    token = uuid4().hex[:12]
    alias = target["ssh"]
    command = inventory_command(alias, token)
    if not terminal("input", command):
        raise CaptureError("Cockpit 터미널에 명령을 입력할 수 없습니다.")

    def finished():
        return terminal("status", token)

    status = wait_for(finished, driver.timeout, "터미널 명령 완료를 확인하지 못했습니다.")
    if status != "0":
        if alias:
            raise CaptureError("SSH 또는 패키지 조회 실패. 해당 Cube의 SSH 키, 호스트 키와 aspkg를 확인합니다.")
        raise CaptureError("터미널 명령 실패. Cube의 uname과 aspkg 실행 권한을 확인합니다.")
    return lambda: finished() == "0"


def capture_list(driver, kind, *traffic_view):
    key = "captureLayout_" + uuid4().hex
    failures = {
        "top-header": "목록 상단에서 열 제목이 가려져 캡처할 수 없습니다.",
        "bottom-header": "목록 하단에서 열 제목이 가려져 캡처할 수 없습니다.",
        "missing-header": "목록 하단에 표시할 열 제목 요소를 찾지 못했습니다.",
        "first": "목록의 첫 항목이 가려져 상단을 캡처할 수 없습니다.",
        "bottom": "목록의 마지막 행 또는 페이지 표시가 가려져 하단을 캡처할 수 없습니다.",
    }
    try:
        driver.script(LIST_SCREENSHOT_LAYOUT, kind, key, *traffic_view)
        images = []
        for position in ("top", "bottom"):
            status = driver.script(SHOW_LIST_SCREEN, key, position)
            if status not in ("more", "done"):
                raise CaptureError(failures.get(status, "목록 화면이 캡처 중에 변경되었습니다."))
            images.append(driver.screenshot())
            if status == "done":
                return images
        raise CaptureError(failures["bottom"])
    finally:
        with suppress(DriverError):
            driver.script(RESTORE_LIST_LAYOUT, key)


def list_traffic_types(driver, network):
    driver.check_origin(network["url"])
    driver.navigate(network["url"])

    def ready():
        return target_route_ready(driver, network) and driver.script(FIND_TRAFFIC_TYPES)

    return wait_for(ready, driver.timeout, "Mold 물리 네트워크의 트래픽 유형을 읽지 못했습니다.")["types"]


def capture_page(driver, target, previous_page=None):
    kind = target["kind"]
    traffic = target.get("traffic_type")
    traffic_view = (traffic, target.get("traffic_table", 0)) if traffic else ()
    css = {**COMMON, **DEFAULTS[kind], **target["selectors"]}
    if target.get("paginate") and kind == "glue":
        loaders = "ngx-datatable .progress-linear, cds-pagination .cds--skeleton, ibm-pagination .cds--skeleton"
        css["busy"] = ", ".join(filter(None, (css["busy"], loaders)))
    url = target["url"]
    parts = urlsplit(url)
    explicit = url != target["login_url"] or parts.path.strip("/") or parts.query or parts.fragment
    if previous_page is not None:
        if (not target_route_ready(driver, target) or
                not driver.script(LIST_PAGINATION, kind, previous_page["page"], *traffic_view)):
            raise CaptureError(f"{kind.title()} 목록에서 다음 페이지를 열지 못했습니다.")
    elif traffic:
        if not target_route_ready(driver, target):
            driver.navigate(url)

        def select_traffic():
            if not target_route_ready(driver, target):
                return False
            status = driver.script(SELECT_TRAFFIC, traffic)
            if status == "missing":
                raise CaptureError(f"이 물리 네트워크에서 {traffic} 트래픽 유형을 찾지 못했습니다.")
            return status

        wait_for(select_traffic, driver.timeout, f"Mold의 {traffic} 트래픽 유형을 열지 못했습니다.")
    elif explicit and not target.get("terminal") and driver.check_origin(url) != url:
        driver.navigate(url)

    wall_state = "route"
    list_page = None

    def ready():
        nonlocal wall_state, list_page
        if driver.field(css["password"]):
            raise CaptureError("인증 실패. 대상 주소에서 로그인 화면이 다시 표시되었습니다.")
        if kind == "wall":
            wall_state = "route"
            if target_route_ready(driver, target):
                wall_state = driver.script(WALL_READY, css["ready"], target.get("ready_text", ""), css["busy"],
                                           "ready" in target["selectors"])
            return wall_state == "ready"
        if not ready_for_capture(driver, target, css):
            return False
        if traffic and not driver.script(TRAFFIC_TABLE_READY, kind, None, *traffic_view):
            return False
        if target.get("paginate"):
            list_page = driver.script(LIST_PAGINATION, kind, None, *traffic_view)
            if previous_page is not None:
                return (list_page is not None and list_page["page"] == previous_page["page"] + 1
                        and list_page["rows"] and list_page["rows"] != previous_page["rows"])
            return list_page is None or (list_page["page"] == 1 and (not list_page["hasNext"] or list_page["rows"]))
        return True

    failure = "화면 로딩 시간 초과. URL, 준비 조건과 대기 시간을 확인합니다."
    if previous_page is not None:
        failure = f"{kind.title()} 다음 페이지의 번호와 목록이 갱신되지 않았습니다."
    if target.get("terminal"):
        ready = run_terminal(driver, target)
        failure = "캡처용 터미널 화면이 변경되었습니다."
    else:
        if kind == "wall":
            def wall_failure():
                return WALL_WAIT_FAILURES.get(wall_state, "Wall 화면 로딩 시간 초과.")

            failure = wall_failure
        wait_for(ready, driver.timeout, failure)
    time.sleep(target["settle_seconds"])
    wait_for(ready, driver.timeout, failure)
    captured_page = list_page
    images = capture_list(driver, kind, *traffic_view) if target.get("paginate") else [driver.screenshot()]
    if not ready() or list_page != captured_page:
        raise CaptureError("캡처 중 화면이 변경되었습니다. 대상 화면을 다시 확인합니다.")
    for png in images:
        if not png.startswith(b"\x89PNG\r\n\x1a\n") or not png.endswith(b"IEND\xaeB\x60\x82"):
            raise CaptureError("캡처 이미지가 완전한 PNG 형식인지 확인합니다.")
    return images, list_page
