import type { AiModel } from './api'
import { t } from './i18n'

const COMPANIES: Record<string, string> = {
  alibaba: 'Alibaba', amazon: 'Amazon', anthropic: 'Anthropic', deepseek: 'DeepSeek', google: 'Google', meta: 'Meta',
  minimax: 'MiniMax', mistral: 'Mistral', moonshotai: 'Moonshot AI', nvidia: 'NVIDIA', openai: 'OpenAI', tencent: 'Tencent',
  xai: 'xAI', xiaomi: 'Xiaomi', zhipuai: 'Z.ai',
}

/** The choices of a <select>: the recommended ones first, then all others by company. */
export function ModelOptions({ models, prices }: { models: AiModel[]; prices?: boolean }) {
  const groups = new Map<string, AiModel[]>()
  for (const m of models) {
    const name = m.recommended ? t('recommended') : COMPANIES[m.company ?? ''] || m.company || t('others')
    groups.set(name, [...(groups.get(name) ?? []), m])
  }
  const options = (list: AiModel[]) => list.map((m) => (
    <option key={m.id} value={m.id}>
      {m.name ?? m.id}{prices && m.input !== undefined && ` · $${m.input} / $${m.output}`}
    </option>
  ))
  if (groups.size < 2) return options(models)
  return [...groups].map(([name, list]) => <optgroup key={name} label={name}>{options(list)}</optgroup>)
}
