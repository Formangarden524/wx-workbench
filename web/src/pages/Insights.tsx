import { Card, Col, Empty, List, Result, Row, Space, Tag, Typography } from 'antd'
import ReactMarkdown from 'react-markdown'
import { useEffect, useState } from 'react'
import { fetchInsightDoc, fetchInsightIndex, fetchInsightMarkdown } from '../api'
import type { InsightIndexEntry } from '../types'

const THEME_COLORS: Record<string, string> = {
  需求: 'geekblue', 痛点: 'red', 行为: 'purple', 金句: 'gold', 知识: 'green',
}

export default function Insights() {
  const [entries, setEntries] = useState<InsightIndexEntry[] | null>(null)
  const [active, setActive] = useState<string | null>(null)
  const [docs, setDocs] = useState<Record<string, { md: string; themes: Record<string, string[]> }>>({})

  useEffect(() => {
    fetchInsightIndex().then((list) => {
      setEntries(list)
      if (list && list.length > 0) setActive(list[0].file)
    })
  }, [])

  useEffect(() => {
    if (!active || docs[active]) return
    Promise.all([fetchInsightMarkdown(active), fetchInsightDoc(active)]).then(([md, doc]) => {
      if (md) {
        setDocs((d) => ({ ...d, [active]: { md, themes: doc?.themes ?? {} } }))
      }
    })
  }, [active, docs])

  if (entries === null) {
    return (
      <Result
        status="info"
        title="暂无深度洞察报告"
        subTitle={'在 Kimi Code 会话中提出分析问题（如“分析 XX 群的需求痛点”），报告写入 insights/ 后自动出现在这里'}
      />
    )
  }
  if (entries.length === 0) return <Empty description="暂无报告" />

  const current = active ? docs[active] : undefined

  return (
    <Row gutter={16}>
      <Col span={7}>
        <List
          header={<Typography.Text strong>报告列表</Typography.Text>}
          dataSource={entries}
          renderItem={(e) => (
            <List.Item
              onClick={() => setActive(e.file)}
              style={{
                cursor: 'pointer',
                background: e.file === active ? '#e6f4ff' : undefined,
                padding: '8px 12px',
              }}
            >
              <Space direction="vertical" size={2}>
                <Typography.Text strong>{e.title}</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {e.session} · {e.created_at}
                </Typography.Text>
              </Space>
            </List.Item>
          )}
        />
      </Col>
      <Col span={17}>
        {!active || !current ? (
          <Card loading={!!active && !current} />
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {Object.entries(current.themes).some(([, v]) => v.length > 0) && (
              <Card title="结构化要点" size="small">
                <Row gutter={[12, 12]}>
                  {Object.entries(current.themes).map(([theme, points]) =>
                    points.length === 0 ? null : (
                      <Col span={theme === '金句' || theme === '知识' ? 24 : 12} key={theme}>
                        <Typography.Title level={5}>
                          <Tag color={THEME_COLORS[theme] ?? 'default'}>{theme}</Tag>
                        </Typography.Title>
                        <ul style={{ margin: 0, paddingLeft: 20 }}>
                          {points.map((p, i) => <li key={i}>{p}</li>)}
                        </ul>
                      </Col>
                    ),
                  )}
                </Row>
              </Card>
            )}
            <Card title="报告正文">
              <div className="markdown-body" style={{ lineHeight: 1.8 }}>
                <ReactMarkdown>{current.md}</ReactMarkdown>
              </div>
            </Card>
          </Space>
        )}
      </Col>
    </Row>
  )
}
