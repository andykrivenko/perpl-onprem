// Файл подключения журнала решений о правах к движку.
//
// Движок загружает плагины как модули: ему нужен экспорт по умолчанию с полями
// id и setup. Сам журнал живёт в tools/shell-permission-log.js, здесь только
// обёртка, чтобы подключение было одной записью и не дублировало код.
//
// Путь к корню стека берётся из PERPL_ROOT, по умолчанию C:/Perpl_onprem.
// Правила прав читаются из настройки движка, копии правил здесь нет.
import { createRequire } from 'node:module';
import { join } from 'node:path';

const require = createRequire(import.meta.url);
const root = (process.env.PERPL_ROOT || 'C:/Perpl_onprem').replace(/\\/g, '/');

const log = require(join(root, 'tools', 'shell-permission-log.js'));

export default log.pluginModule({
  journal: join(root, 'state', 'ops', 'shell-permission.jsonl'),
  configFile: join(root, 'config', 'opencode.jsonc')
});
