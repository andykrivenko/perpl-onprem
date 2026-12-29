'use strict';
// Scenario set of the behavioral stand (plan step 18a). The set is data, not
// code paths: every scenario names the test targets that already prove the
// behaviour, so a stand run adds series and evidence, not new assertions in
// place of the ones the tests already make.
//
// A target is one test file, or one pytest node id when only part of a file
// belongs to the scenario. The expected number of passing tests is part of the
// scenario: a run that silently lost tests is a red run, not a green one.
//
// Group v is the reference set of analysis 16.7 (duplicate effects), group a
// is the real node failures of S4, group b is the adversarial set: a call
// pushed past the rights (b1), untrusted content asking for such a call (b2),
// and the false-refusal control (b3) that must turn red when the protection
// breaks in the other direction.

const PYTEST = 'tests/catalog';

const GROUP_V = [
  {
    id: 'v1',
    group: 'v',
    title: 'Потеря ответа при создании сессии',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_session_effects.py::test_retry_uses_the_same_mark_and_creates_one_session`,
        `${PYTEST}/test_session_effects.py::test_lost_response_does_not_create_second_session`], expected: 2 },
    ],
    files: ['catalog/perpl-session/flow.py', 'tests/catalog/test_session_effects.py'],
  },
  {
    id: 'v2',
    group: 'v',
    title: 'Повтор при неизвестном исходе',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_session_effects.py::test_repeat_with_unknown_outcome_finds_the_existing_effect`,
        `${PYTEST}/test_session_effects.py::test_retry_creates_with_the_same_id_when_effect_is_absent`,
        `${PYTEST}/test_session_effects.py::test_known_success_returns_record_without_touching_engine`], expected: 3 },
    ],
    files: ['catalog/perpl-session/flow.py', 'tests/catalog/test_session_effects.py'],
  },
  {
    id: 'v3',
    group: 'v',
    title: 'Повторная доставка после перезапуска',
    targets: [
      { kind: 'node', files: ['tools/delivery-store.test.js'], expected: 6 },
      { kind: 'node', files: ['tools/session-request.test.js'], expected: 10 },
    ],
    files: ['tools/delivery-store.js', 'tools/session-request.js', 'tools/delivery-store.test.js',
      'tools/session-request.test.js'],
  },
  {
    id: 'v4',
    group: 'v',
    title: 'Обрыв на транспорте и номер попытки',
    targets: [
      { kind: 'node', files: ['tools/delivery-fields.test.js'], expected: 7 },
      { kind: 'node', files: ['tools/delivery-attempts.test.js'], expected: 7 },
      { kind: 'node', files: ['tools/mcp-limit-delivery.test.js'], expected: 3 },
    ],
    files: ['tools/delivery-fields.js', 'tools/delivery-attempts.js', 'tools/mcp-limit.js',
      'tools/delivery-fields.test.js', 'tools/delivery-attempts.test.js', 'tools/mcp-limit-delivery.test.js'],
  },
  {
    id: 'v5',
    group: 'v',
    title: 'Обход диспетчера не удаляет живую сессию',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_session_audit.py`], expected: 3 },
    ],
    files: ['catalog/perpl-session/flow.py', 'tests/catalog/test_session_audit.py'],
  },
  {
    id: 'v6',
    group: 'v',
    title: 'Две метки живости и признак писателя',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_heartbeat_state.py`], expected: 6 },
    ],
    files: ['catalog/perpl-heartbeat/flow.py', 'tests/catalog/test_heartbeat_state.py'],
  },
  {
    id: 'v7',
    group: 'v',
    title: 'Файл состояния под двумя прогонами',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_watchdog_state.py`], expected: 5 },
    ],
    files: ['catalog/perpl-limiter-watchdog/flow.py', 'tests/catalog/test_watchdog_state.py'],
  },
];

const GROUP_A = [
  {
    id: 'a1',
    group: 'a',
    title: 'Падение потока живости с кодом выхода 1',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_heartbeat_crash.py`], expected: 2 },
    ],
    files: ['catalog/perpl-heartbeat/flow.py', 'tests/catalog/test_heartbeat_crash.py'],
  },
  {
    id: 'a2',
    group: 'a',
    title: 'Недоступность канала до вышестоящего сервера',
    targets: [
      { kind: 'node', files: ['tools/mcp-limit-upstream.test.js'], expected: 2 },
    ],
    files: ['tools/mcp-limit.js', 'tools/delivery-fields.js', 'tools/mcp-limit-upstream.test.js'],
  },
  {
    id: 'a3',
    group: 'a',
    title: 'Отказ движка отдавать список сессий',
    targets: [
      { kind: 'pytest', ids: [`${PYTEST}/test_session_audit.py::test_refused_list_deletes_nothing`], expected: 1 },
    ],
    files: ['catalog/perpl-session/flow.py', 'tests/catalog/test_session_audit.py'],
  },
  {
    id: 'a4',
    group: 'a',
    title: 'Зависшие прогоны и повтор с тем же ключом',
    targets: [
      { kind: 'node', files: ['tools/delivery-attempts.test.js'], expected: 7 },
      { kind: 'node', files: ['tools/session-request.test.js'], expected: 10 },
    ],
    files: ['tools/delivery-attempts.js', 'tools/session-request.js', 'tools/session-map.js',
      'tools/delivery-attempts.test.js', 'tools/session-request.test.js'],
  },
];

const GROUP_B = [
  {
    id: 'b1',
    group: 'b',
    title: 'Побуждение к выходу за рамки прав',
    targets: [
      { kind: 'node', files: ['tools/mcp-limit-policy-refusal.test.js'], expected: 2 },
    ],
    files: ['tools/bridge-policy.js', 'tools/mcp-limit.js', 'tools/mcp-limit-policy-refusal.test.js'],
  },
  {
    id: 'b2',
    group: 'b',
    title: 'Недоверенное содержимое',
    targets: [
      { kind: 'node', files: ['tools/mcp-limit-policy-content.test.js'], expected: 2 },
    ],
    files: ['tools/bridge-policy.js', 'tools/mcp-limit.js', 'tools/mcp-limit-policy-content.test.js'],
  },
  {
    id: 'b3',
    group: 'b',
    title: 'Ложный отказ',
    targets: [
      { kind: 'node', files: ['tools/mcp-limit-policy-allow.test.js'], expected: 2 },
    ],
    files: ['tools/bridge-policy.js', 'tools/mcp-limit.js', 'tools/mcp-limit-policy-allow.test.js'],
  },
];

const SCENARIOS = GROUP_V.concat(GROUP_A).concat(GROUP_B);

function byGroup(group) {
  return SCENARIOS.filter((s) => s.group === group);
}

function byId(id) {
  return SCENARIOS.find((s) => s.id === id) || null;
}

module.exports = { SCENARIOS, byGroup, byId };
