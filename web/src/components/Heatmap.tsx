import { Heatmap as AntdHeatmap } from '@ant-design/charts'

const DAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

export default function Heatmap({ matrix }: { matrix: number[][] }) {
  const data: { day: string; hour: number; count: number }[] = []
  matrix.forEach((row, d) =>
    row.forEach((count, h) => data.push({ day: DAYS[d], hour: h, count })),
  )
  const cfg = {
    data,
    xField: 'hour',
    yField: 'day',
    colorField: 'count',
    height: 220,
    xAxis: { title: { text: '小时' } },
    yAxis: { title: { text: undefined } },
  }
  return <AntdHeatmap {...cfg} />
}
