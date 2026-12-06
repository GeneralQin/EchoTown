// 五个角色的展示用元数据。台词与简介只是界面氛围文案，不是团队确认的正式角色设定。
export type CharId = 'mayor' | 'guard' | 'resident' | 'teacher' | 'doctor'
// 只增不删：窗口 M 新增 think / salute / phone / read 供标题页与选角页使用
export type PoseName = 'idle' | 'wave' | 'hold' | 'cross' | 'lantern' | 'point' | 'think' | 'salute' | 'phone' | 'read'

export interface CastMeta {
  id: CharId
  name: string
  role: string
  tagline: string
  pose: PoseName
  selectable: boolean
  accent: string
  lines: string[]
}

export const CAST: CastMeta[] = [
  { id: 'mayor', name: '镇长', role: 'MAYOR', tagline: '公告的发布者', pose: 'cross', selectable: false, accent: '#e0b95e',
    lines: ['请不要传播未经证实的消息。', '钟楼只是设备故障。', '今晚，请保持正常的生活秩序。'] },
  { id: 'guard', name: '守卫', role: 'GUARD', tagline: '夜里站岗的人', pose: 'lantern', selectable: false, accent: '#6f9bdc',
    lines: ['夜里风有点大。', '我只负责站岗。', '档案馆？现在不开放。'] },
  { id: 'resident', name: '居民', role: 'RESIDENT', tagline: '收到短信的人', pose: 'phone', selectable: true, accent: '#f08a4b',
    lines: ['那条短信……是谁发的？', '钟声怎么没响？', '我是不是该去档案馆看看？'] },
  { id: 'teacher', name: '教师', role: 'TEACHER', tagline: '同样收到短信的人', pose: 'read', selectable: true, accent: '#4fc3bb',
    lines: ['先别急，证据比传闻重要。', '时间对不上，总有哪里不对。', '学生们都睡了吗……'] },
  { id: 'doctor', name: '医生', role: 'DOCTOR', tagline: '诊所灯还亮着的人', pose: 'wave', selectable: false, accent: '#e8eef8',
    lines: ['诊所的灯还亮着。', '有人不舒服随时来找我。', '这个镇子今晚太安静了。'] },
]

export const castById = (id: string) => CAST.find((row) => row.id === id)
export const castIndex = (id: string) => Math.max(0, CAST.findIndex((row) => row.id === id))
