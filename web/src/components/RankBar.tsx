import { Bar } from '@ant-design/charts'

interface Row {
  name: string
  value: number
}

export default function RankBar({ data, color = '#1677ff' }: { data: Row[]; color?: string }) {
  if (data.length === 0) return null
  const cfg = {
    data: data.slice(0, 20),
    xField: 'value',
    yField: 'name',
    height: Math.max(200, data.slice(0, 20).length * 28),
    color,
    xAxis: { title: { text: undefined } },
    yAxis: { title: { text: undefined } },
    label: { position: 'right' as const },
  }
  return <Bar {...cfg} />
}
