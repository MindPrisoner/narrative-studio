import { test, expect } from '@playwright/test'
import { randomUUID } from 'node:crypto'

test('草稿恢复、查找替换、版本记录、排序与统计', async ({ page }) => {
  await page.goto('/')
  const post = async (path, data) => {
    const response = await page.request.post('/api/' + path, { data, headers: { 'X-Studio': '1' } })
    expect(response.ok()).toBeTruthy()
    return response.json()
  }
  const user = await post('auth/register', { username: randomUUID(), password: randomUUID() })
  const work = await post('works', { title: '编辑体验测试' })
  const chapter = await post('works/' + work.id + '/chapters', {
    title: '潮声', content: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: '铜钟响了。' }] }] },
  })
  await post('works/' + work.id + '/chapters', { title: '归航' })
  await page.evaluate(({ user, work, chapter }) => {
    localStorage.setItem('narrative:workspace:' + user.id, String(work.id))
    localStorage.setItem('narrative:chapter:' + user.id + ':' + work.id, String(chapter.id))
    localStorage.setItem('narrative:draft:' + user.id + ':' + work.id + ':' + chapter.id + ':test',
      JSON.stringify({ version: chapter.version, updated: Date.now(),
        content: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: '铜钟响了两次。' }] }] } }))
  }, { user, work, chapter })
  await page.reload()
  await expect(page.getByText('发现此设备上的未完成草稿')).toBeVisible()
  await page.getByRole('button', { name: '恢复草稿' }).click()
  await expect(page.getByRole('textbox', { name: '章节正文' })).toHaveText('铜钟响了两次。')
  await page.getByTitle('查找与替换').click()
  await page.getByLabel('查找', { exact: true }).fill('铜钟')
  await page.getByLabel('替换为').fill('铜铃')
  await page.getByRole('button', { name: '全部替换' }).click()
  await expect(page.getByRole('textbox', { name: '章节正文' })).toHaveText('铜铃响了两次。')
  await page.getByTitle('记录版本').click()
  await expect(page.getByText('版本已记录')).toBeVisible()
  await page.getByTitle('章节排序').click()
  await page.getByRole('button', { name: '下移 潮声' }).click()
  await expect(page.getByRole('button', { name: '上移 潮声' })).toBeVisible()
  await page.getByRole('button', { name: '统计', exact: true }).click()
  await expect(page.getByRole('heading', { name: '创作统计' })).toBeVisible()
  await page.getByLabel('作品目标字数').fill('10000')
  await expect(page.getByText('完成 0%')).toBeVisible()
})
