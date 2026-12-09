import { Alert, Card, Col, Empty, Result, Row, Segmented, Space, Statistic, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchBuildMeta, fetchOverview } from '../api'
import type { BuildMeta, OverviewItem } from '../types'

export default function Overview({ onOpen }: { onOpen: (s: Selection) => void }) {
  const [items, setItems] = useState<OverviewItem[] | null>(null)
  const [meta, setMeta] = useState<BuildMeta | null>(null)
  const [sortBy, setSortBy] = useState<'msg' | 'active'>('msg')

  useEffect(() => {
    fetchOverview().then(setItems)
    fetchBuildMeta().then(setMeta)
  }, [])

  if (items === null) {
    return (
      <Result
        status="info"
        title="暂无统计数据"
        subTitle="请先运行生成器：./.venv/bin/python scripts/build_data.py"
      />
    )
  }
  if (items.length === 0) return <Empty description="没有可分析的会话" />

  // last_active 为 null 的排最后
  const sorted = [...items].sort((a, b) =>
    sortBy === 'msg'
      ? b.msg_count - a.msg_count
      : (b.last_active ?? 0) - (a.last_active ?? 0),
  )

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {meta && meta.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={`生成警告 ${meta.warnings.length} 条`}
          description={
            <ul style={{ margin: 0, paddingLeft: 20 }}>
              {meta.warnings.slice(0, 5).map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          }
        />
      )}
      <Space size={16} wrap>
        {meta && (
          <Typography.Text type="secondary">
            数据范围：{meta.label} · {meta.session_count} 个会话 ·{' '}
            {meta.total_messages.toLocaleString()} 条消息 · 构建于 {meta.built_at}
          </Typography.Text>
        )}
        <Segmented
          value={sortBy}
          onChange={(v) => setSortBy(v as 'msg' | 'active')}
          options={[
            { label: '按消息量', value: 'msg' },
            { label: '按最近活跃', value: 'active' },
          ]}
        />
      </Space>
      <Row gutter={[16, 16]}>
        {sorted.map((it) => (
          <Col xs={24} sm={12} lg={8} xl={6} key={it.session_id}>
            <Card
              hoverable
              title={
                <Space>
                  <Tag color={it.type === 'group' ? 'blue' : 'green'}>
                    {it.type === 'group' ? '群聊' : '私聊'}
                  </Tag>
                  <span style={{ wordBreak: 'break-all' }}>{it.name}</span>
                </Space>
              }
              onClick={() =>
                onOpen({ id: it.session_id, type: it.type, name: it.name })
              }
            >
              <Space size="large">
                <Statistic title="消息数" value={it.msg_count} />
                <Statistic
                  title={it.type === 'group' ? '成员数' : '对象'}
                  value={it.member_count ?? '—'}
                />
                <Statistic
                  title="最后活跃"
                  value={
                    it.last_active ? dayjs.unix(it.last_active).format('MM-DD HH:mm') : '—'
                  }
                />
              </Space>
              <div style={{ marginTop: 12 }}>
                {it.top_topic_words.map((w) => (
                  <Tag key={w}>{w}</Tag>
                ))}
              </div>
            </Card>
          </Col>
        ))}
      </Row>
    </Space>
  )
}
