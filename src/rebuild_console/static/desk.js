async function fetchRecord(path, body) {
  const request = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
  };
  const response = await fetch(path, request);
  const document = await response.json();
  if (!response.ok) throw new Error(`服务返回 ${response.status}`);
  return document;
}

function cell(tag, content, style) {
  const element = document.createElement(tag);
  if (style) element.className = style;
  element.textContent = content;
  return element;
}

function caption(parent, title, detail) {
  const row = cell('div', '', 'metric');
  row.append(cell('dt', title), cell('dd', detail));
  parent.append(row);
}

function replace(target, parts) {
  document.querySelector(target).replaceChildren(...parts);
}

const localized = {
  SWITCH_INDEX_ALIAS:'批准切换', HOLD_INDEX_ALIAS:'暂停切换',
  ALLOCATE_TEST_FIRINGS:'下达试烧单', DEFER_NO_COMPATIBLE_KILN:'留待排窑',
  SIGN_PLANT_CATALOG:'同意上线', RETURN_CATALOG_FOR_REVIEW:'退回复核',
  ISSUE_TRAINING_SEATS:'发放培训席位', HOLD_TRAINING_SEATS:'暂缓培训席位',
  ISSUE_TIME_GRID:'已证实规则', PENDING_STREET_AUTHORITY:'待路政核实', ASK_LOCATION_OR_TIME:'待补位置或时段',
  PROTECTED_LOT_LOST:'受保护拍品缺失', ROLLBACK_NOT_READY:'回退代际未设置',
  RESTRICTED_ITEM_EXPOSED:'首屏出现禁售苗', REGION_GAIN_MISSED:'地区指标未达标',
  CALIBRATION_UNRELIABLE:'校准误差超标', NO_SUPPORTED_DEVICE:'样本支持不足',
  SERVING:'旧代际服务中', SWITCHED:'候选代际已上线', ROLLED_BACK:'已回退旧代际'
};

let lastReceipt = null;

async function renderScenario(form, evaluate) {
  const mark = document.querySelector('#state');
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  form.setAttribute('aria-busy','true');
  try {
    const name = new FormData(form).get('scenario');
    const source = await fetchRecord(`/api/scenarios/${name}`);
    const result = await fetchRecord('/api/run', source.values);
    evaluate(result);
    mark.textContent = localized[result.result.decision] ?? result.result.decision;
    mark.dataset.decision = result.result.decision;
  } catch (error) {
    mark.textContent = `暂时无法运行。${error.message}`;
    delete mark.dataset.decision;
  } finally {
    submit.disabled = false;
    form.removeAttribute('aria-busy');
  }
}

function bind(evaluate) {
  const form = document.querySelector('form');
  form.addEventListener('submit', event => {
    event.preventDefault();
    renderScenario(form, evaluate);
  });
  renderScenario(form, evaluate);
}

async function refreshOnline() {
  const state = await fetchRecord('/api/switchboard');
  const panel = document.querySelector('#online-state');
  panel.replaceChildren();
  caption(panel, '在线代际', state.live);
  caption(panel, '执行状态', localized[state.status] ?? state.status);
  caption(panel, '屏蔽拍品', state.tombstones.length ? state.tombstones.join('、') : '无');
  const signed = lastReceipt && lastReceipt.result.decision === 'SWITCH_INDEX_ALIAS';
  document.querySelector('#execute').disabled = !(signed && state.status !== 'SWITCHED');
  document.querySelector('#rollback').disabled = state.status !== 'SWITCHED';
}

async function onlineAction(path, body) {
  const mark = document.querySelector('#lookup-result');
  try {
    const reply = await fetchRecord(path, body);
    if (reply.order_valid === false) {
      mark.textContent = `候选漏检 ${reply.missing_terms.join('、')}，原切换单已失效并回退`;
    } else if (reply.tombstoned) {
      mark.textContent = `已屏蔽 ${reply.lot}，其余拍品照常可查`;
    } else if (reply.order_valid === true) {
      mark.textContent = '更正复核通过，切换单继续有效';
    } else {
      mark.textContent = `操作完成，在线代际 ${reply.live}`;
    }
  } catch (error) {
    mark.textContent = `操作被拒绝。${error.message}`;
  }
  await refreshOnline();
}

function bindOnline() {
  document.querySelector('#execute').addEventListener('click', () => {
    if (lastReceipt) onlineAction('/api/switchboard/execute', lastReceipt);
  });
  document.querySelector('#rollback').addEventListener('click', () => {
    onlineAction('/api/switchboard/rollback', {});
  });
  document.querySelector('#withdraw-form').addEventListener('submit', event => {
    event.preventDefault();
    onlineAction('/api/switchboard/withdraw', {lot: new FormData(event.target).get('lot')});
  });
  document.querySelector('#correct-form').addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(event.target);
    onlineAction('/api/switchboard/correct', {
      lot: data.get('lot'), name: data.get('name'), state: 'live', scope: 'public'
    });
  });
  document.querySelector('#lookup-form').addEventListener('submit', async event => {
    event.preventDefault();
    const term = new FormData(event.target).get('term');
    const reply = await fetchRecord(`/api/switchboard/lookup?term=${encodeURIComponent(term)}`);
    document.querySelector('#lookup-result').textContent = reply.lots.length
      ? `「${term}」命中：${reply.lots.join('、')}`
      : `「${term}」在线查不到拍品`;
  });
  refreshOnline();
}

bind(receipt => {
  lastReceipt = receipt;
  const row = receipt.result;
  const stats = document.querySelector('#metrics');
  stats.replaceChildren();
  caption(stats, '回退代际', row.rollback || '缺失');
  caption(stats, '新上架拍品', row.comparison.added.length);
  caption(stats, '漏收拍品', row.comparison.missing.length);
  caption(stats, '非预期漏检', `${(row.comparison.loss * 100).toFixed(1)}%`);
  document.querySelector('#fingerprint').textContent = row.new_generation ?? '切换指令未签发';
  replace('#blocks', row.reasons.length ? row.reasons.map(reason => cell('li',localized[reason] ?? reason)) : [cell('li','无')]);
  replace('#tail', row.events.length ? row.events.map(event => cell('li',`${event.lot} · ${event.event}`)) : [cell('li','本代无撤拍或待处理事件')]);
  document.querySelector('#receipt').textContent = `发布回执 ${receipt.receipt_sha256.slice(0,16)}`;
  refreshOnline();
});

bindOnline();
