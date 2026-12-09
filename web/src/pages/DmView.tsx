import { Card, Col, Empty, Result, Row, Space, Statistic, Table, Tabs, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchDmPack } from '../api'
import Heatmap from '../components/Heatmap'
import RankBar from '../components/RankBar'
import type { DmPack } from '../types'

export default function DmView({ selected }: { selected: Selection | null }) {
  const [pack, setPack] = useState<DmPack | null | undefined>(undefined)

  const id = selected?.type === 'dm' ? selected.id : null
  useEffect(() => {
    setPack(undefined)
    if (id) fetchDmPack(id).then(setPack)
  }, [id])

  if (!id) {
    return <Result status="info" title='请先在"总览"页选择一个私聊' />
  }
  if (pack === null) {
    return <Result status="404" title="该会话暂无统计数据" subTitle="请重新运行生成器" />
  }
  if (pack === undefined) return <Card loading />

  const me = pack.sides.find((s) => s.who === 'me')
  const other = pack.sides.find((s) => s.who === 'other')
  const meWords = new Set(me?.top_words.map((w) => w.word) ?? [])

  const compareRows = (other?.top_words ?? []).slice(0, 30).map((w) => ({
    key: w.word,
    word: w.word,
    otherCount: w.count,
    meFocus: meWords.has(w.word) ? '双方共同' : '对方独有',
  }))

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Typography.Title level={4} style={{ margin: 0 }}>
        与 {pack.name} 的对话分析
      </Typography.Title>

      <Row gutter={16}>
        {pack.sides.map((s) => (
          <Col span={12} key={s.who}>
            <Card title={s.who === 'me' ? `我（${s.name}）` : `对方（${s.name}）`}>
              <Space size="large">
                <Statistic title="消息数" value={s.msg_count} />
                <Statistic title="字数" value={s.char_count} />
              </Space>
              <div style={{ marginTop: 12 }}>
                <RankBar
                  color={s.who === 'me' ? '#1677ff' : '#fa8c16'}
                  data={s.top_words.slice(0, 10).map((w) => ({ name: w.word, value: w.count }))}
                />
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={16}>
        <Col xs={24} lg={12}>
          <Card title="活跃时段对比">
            <Heatmap matrix={pack.activity_heatmap} />
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="对方 TOP 关键词与关注点">
            <Table
              size="small"
              rowKey="key"
              dataSource={compareRows}
              pagination={{ pageSize: 10 }}
              locale={{ emptyText: '暂无数据' }}
              columns={[
                { title: '关键词', dataIndex: 'word' },
                { title: '对方频次', dataIndex: 'otherCount', width: 100 },
                {
                  title: '关注点', dataIndex: 'meFocus', width: 110,
                  render: (v: string) =>
                    v === '双方共同' ? <Tag color="green">{v}</Tag> : <Tag>{v}</Tag>,
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card title="交换的内容">
        <Tabs
          size="small"
          items={[
            { key: 'links', label: `链接（${pack.shares.links.length}）`,
              children: <ShareTable rows={pack.shares.links} label="标题" /> },
            { key: 'files', label: `文件（${pack.shares.files.length}）`,
              children: <ShareTable rows={pack.shares.files} label="文件名" /> },
            { key: 'miniprograms', label: `小程序（${pack.shares.miniprograms.length}）`,
              children: <ShareTable rows={pack.shares.miniprograms} label="名称" /> },
          ]}
        />
      </Card>
    </Space>
  )
}

function ShareTable({ rows, label }: { rows: DmPack['shares']['links']; label: string }) {
  if (rows.length === 0) return <Empty description="暂无记录" />
  return (
    <Table
      size="small"
      rowKey={(r) => `${r.ts}-${r.sender}`}
      pagination={{ pageSize: 10 }}
      dataSource={rows}
      columns={[
        { title: label, dataIndex: 'title',
          render: (v: string, r: DmPack['shares']['links'][number]) =>
            r.url ? <a href={r.url} target="_blank" rel="noreferrer">{v || r.url}</a> : (v || r.name) },
        { title: '分享者', dataIndex: 'sender', width: 140 },
        { title: '时间', dataIndex: 'ts', width: 150,
          render: (ts: number) => dayjs.unix(ts).format('YYYY-MM-DD HH:mm') },
      ]}
    />
  )
}
