import { useEffect, useState } from 'react'
import { api, message } from './api'
import { readSetting, writeSetting } from './storage'

type Totals = { chapter_count: number; word_count: number; volume_count: number }
type Activity = { date: string; change: number }

export function Statistics({ path, userId, workId }: { path: string; userId: number; workId: number }) {
  const [totals, setTotals] = useState<Totals>()
  const [activity, setActivity] = useState<Activity[]>([])
  const [error, setError] = useState('')
  const key = `narrative:goal:${userId}:${workId}`
  const [goal, setGoal] = useState(() => readSetting(key) || '')
  useEffect(() => {
    Promise.all([api<Totals>(path + '/stats'), api<Activity[]>(path + '/stats/activity')])
      .then(([stats, days]) => { setTotals(stats); setActivity(days) }).catch(e => setError(message(e)))
  }, [path])
  const max = Math.max(1, ...activity.map(day => Math.abs(day.change)))
  return <section className="section statistics">
    <span className="eyebrow">WRITING ACTIVITY</span><h1>创作统计</h1>
    <p className="subtle">查看作品规模和最近 30 天的字数变化。</p>
    {error && <p role="alert">{error}</p>}
    <div className="statTiles">
      {([['作品字数', totals?.word_count], ['章节', totals?.chapter_count], ['分卷', totals?.volume_count]] as const)
        .map(([label, value]) => <article key={label}><small>{label}</small><strong>{value?.toLocaleString() ?? '—'}</strong></article>)}
    </div>
    <div className="statPanel">
      <h2>创作目标</h2>
      <label>作品目标字数（仅保存在此设备）
        <input type="number" min={1} max={1000000000} value={goal} onChange={e => {
          const value = e.target.value
          setGoal(value)
          writeSetting(key, value && Number(value) > 0 ? value : null)
        }} />
      </label>
      {Number(goal) > 0 && <><progress max={Number(goal)} value={totals?.word_count || 0} />
        <small>完成 {Math.min(100, Math.round((totals?.word_count || 0) / Number(goal) * 100))}%</small></>}
    </div>
    <div className="statPanel">
      <h2>每日字数变化</h2><p className="subtle">按 UTC 日期汇总版本净增减，删除章节不计入历史。</p>
      <div className="activityChart" aria-label="最近 30 天字数变化">
        {activity.map(day => <div key={day.date} className={day.change < 0 ? 'negative' : ''}
          style={{ height: Math.max(3, Math.abs(day.change) / max * 100) + '%' }}
          title={day.date + ' · ' + day.change + ' 字'} />)}
      </div>
      <details><summary>查看每日明细</summary><table><thead><tr><th>日期</th><th>净变化</th></tr></thead>
        <tbody>{activity.map(day => <tr key={day.date}><td>{day.date}</td><td>{day.change}</td></tr>)}</tbody></table>
      </details>
    </div>
  </section>
}
