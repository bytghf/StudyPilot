// 只接受有限的数据结构。图形不依赖课程、知识点名称或题目模板。
type Cell = { text: string; active: boolean }
type Row = { name: string; values: Cell[] }
export type Point = [number, number]
export type Series = { name: string; points: Point[] }
export type Scene = { note: string; rows: Row[]; lines: Series[] }
export type Lesson = { title: string; steps: Scene[] }

function requireValue(ok: unknown): asserts ok {
  if (!ok) throw new Error('图解数据不完整')
}
function label(input: unknown, length: number) {
  requireValue(typeof input === 'string' && input.length <= length)
  return input.trim()
}
function list(input: unknown, length: number): unknown[] {
  requireValue(Array.isArray(input) && input.length && input.length <= length)
  return input
}
function record(input: unknown): Record<string, unknown> {
  requireValue(input && typeof input === 'object' && !Array.isArray(input))
  return input as Record<string, unknown>
}

function parseStep(input: unknown): Scene {
  const step = record(input)
  const note = label(step.note ?? '', 360)
  const rows =
    step.rows == null
      ? []
      : list(step.rows, 10).map(row => {
          const [name, ...cells] = list(row, 17)
          requireValue(cells.length)
          return {
            name: label(name, 42),
            values: cells.map(value => {
              const text =
                typeof value === 'number' && Number.isFinite(value)
                  ? String(value)
                  : label(value, 100)
              return { text: text.replace(/^\*/, ''), active: text.startsWith('*') }
            }),
          }
        })
  const lines =
    step.lines == null
      ? []
      : list(step.lines, 6).map(item => {
          const line = record(item)
          const points = list(line.points, 60).map((point): Point => {
            requireValue(
              Array.isArray(point) &&
                point.length === 2 &&
                point.every(n => Number.isFinite(n) && Math.abs(n) <= 1e9)
            )
            return [point[0], point[1]]
          })
          return { name: label(line.name, 60), points }
        })
  requireValue(lines.length || rows.length)
  return { note, rows, lines }
}

export function parseLesson(source: string): Lesson | null {
  if (source.length > 24000) return null
  try {
    const data = record(JSON.parse(source))
    const title = label(data.title ?? '知识图解', 96)
    const steps = list(data.steps ?? [data], 8).map(parseStep)
    return { title, steps }
  } catch {
    return null
  }
}

// 同一道题的全部步骤使用同一坐标系，避免不同量级被误读。
export function limits(steps: Scene[], axis: 0 | 1): [number, number] {
  const values = steps.flatMap(step => step.lines.flatMap(line => line.points.map(p => p[axis])))
  const low = Math.min(...values, 0)
  const high = Math.max(...values, 0)
  return low === high || high - low < 1e-12 ? [-1, 1] : [low, high]
}
