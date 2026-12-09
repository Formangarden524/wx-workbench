import {
  Card, Col, Drawer, List, Result, Row, Segmented, Space,
  Statistic, Table, Tabs, Tag, Typography,
} from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchGroupPack } from '../api'
import Heatmap from '../components/Heatmap'
import RankBar from '../components/RankBar'
import type { GroupPack } from '../types'

const TYPE_LABEL: Record<string, string> = {
  text: '文本', image: '图片', voice: '语音', video: '视频',
  app: '应用/链接', system: '系统', emoji: '表情', location: '位置',
}

export default function GroupView({ selected }: { selected: Selection | null }) {
  const [pack, setPack] = useState<GroupPack | null | undefined>(undefined)
  const [rankBy, setRankBy] = useState<'条数' | '字数'>('条数')
  const [sampleWord, setSampleWord] = useState<string | null>(null)

  const id = selected?.type === 'group' ? selected.id : null
  useEffect(() => {
    setPack(undefined)
    if (id) fetchGroupPack(id).then(setPack)
  }, [id])

  if (!id) {
    return <Result status="info" title='请先在"总览"页选择一个群聊' />
  }
  if (pack === null) {
    return <Result status="404" title="该群暂无统计数据" subTitle="请重新运行生成器" />
  }
  if (pack === undefined) return <Card loading />

  const rankData = [...pack.members]
    .map((m) => ({
      name: `${m.name}${m.from_merged ? '（含折叠）' : ''}`,
      value: rankBy === '条数' ? m.msg_count : m.char_count,
    }))
    .sort((a, b) => b.value - a.value)

  const topicRows = pack.topics.top_words.map((w) => ({
    key: w.word, word: w.word, tfidf: w.tfidf, samples: w.sample_msg_ids,
  }))

  const quoteColumns = [
    { title: '金句候选', dataIndex: 'text', ellipsis: true },
    { title: '谁说的', dataIndex: 'sender', width: 120 },
    {
      title: '时间', dataIndex: 'ts', width: 150,
      render: (ts: number) => dayjs.unix(ts).format('YYYY-MM-DD HH:mm'),
    },
    { title: '被引用', dataIndex: 'quoted_count', width: 80 },
    { title: '评分', dataIndex: 'score', width: 80 },
  ]

  const shareTab = (rows: GroupPack['shares']['links'], label: string) => (
    <Table
      size="small"
      rowKey={(r) => `${r.ts}-${r.sender}`}
      pagination={{ pageSize: 10 }}
      dataSource={rows}
      columns={[
        { title: label, dataIndex: 'title', render: (v: string, r: GroupPack['shares']['links'][number]) =>
            r.url ? <a href={r.url} target="_blank" rel="noreferrer">{v || r.url}</a> : (v || r.name) },
        { title: '分享者', dataIndex: 'sender', width: 120 },
        { title: '时间', dataIndex: 'ts', width: 150,
          render: (ts: number) => dayjs.unix(ts).format('MM-DD HH:mm') },
      ]}
    />
  )

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Typography.Title level={4} style={{ margin: 0 }}>{pack.name}</Typography.Title>
      <Row gutter={16}>
        <Col flex="auto">
          <Card
            title="成员发言排行"
            extra={
              <Segmented value={rankBy} onChange={(v) => setRankBy(v as '条数' | '字数')}
                options={['条数', '字数']} />
            }
          >
            <RankBar data={rankData} />
          </Card>
        </Col>
        <Col flex="340px">
          <Card title="消息类型分布">
            <RankBar
              color="#52c41a"
              data={pack.msg_type_dist.map((d) => ({
                name: TYPE_LABEL[d.type] ?? d.type, value: d.count,
              }))}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col xs={24} lg={12}>
          <Card title="活跃时段（近7×24小时分布）">
            <Heatmap matrix={pack.activity_heatmap} />
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="互动关系 TOP">
            <Tabs
              size="small"
              items={[
                {
                  key: 'at', label: '@ 互动',
                  children: (
                    <List
                      size="small"
                      dataSource={pack.interactions.at_pairs.slice(0, 15)}
                      locale={{ emptyText: '暂无 @ 互动' }}
                      renderItem={(p) => (
                        <List.Item>
                          {p.from} → {p.to} <Tag>{p.count} 次</Tag>
                        </List.Item>
                      )}
                    />
                  ),
                },
                {
                  key: 'quote', label: '引用回复',
                  children: (
                    <List
                      size="small"
                      dataSource={pack.interactions.quote_pairs.slice(0, 15)}
                      locale={{ emptyText: '暂无引用回复' }}
                      renderItem={(p) => (
                        <List.Item>
                          {p.from} 引用 {p.to} <Tag>{p.count} 次</Tag>
                        </List.Item>
                      )}
                    />
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card title="高频话题（TF-IDF）">
        <Table
          size="small"
          rowKey="key"
          dataSource={topicRows}
          pagination={{ pageSize: 10 }}
          onRow={(r) => ({ onClick: () => setSampleWord(r.word), style: { cursor: 'pointer' } })}
          columns={[
            { title: '词', dataIndex: 'word', width: 160 },
            { title: 'TF-IDF ×1000', dataIndex: 'tfidf', width: 140 },
            {
              title: '样本消息', dataIndex: 'samples',
              render: (ids: string[]) => ids.map((id) => <Tag key={id}>{id.slice(-6)}</Tag>),
            },
          ]}
        />
        {pack.topics.bigrams.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <Typography.Text strong>高频短语：</Typography.Text>
            {pack.topics.bigrams.slice(0, 12).map((b) => (
              <Tag key={b.phrase}>{b.phrase}（{b.count}）</Tag>
            ))}
          </div>
        )}
      </Card>

      <Card title="金句候选" extra={<Tag color="gold">启发式筛选，待人工确认</Tag>}>
        <Table
          size="small"
          rowKey={(r) => r.text.slice(0, 24) + r.ts}
          dataSource={pack.quotes_candidates}
          columns={quoteColumns}
          pagination={{ pageSize: 5 }}
          locale={{ emptyText: '暂无候选金句' }}
        />
      </Card>

      <Card title="分享内容榜">
        <Tabs
          size="small"
          items={[
            { key: 'links', label: `链接（${pack.shares.links.length}）`,
              children: shareTab(pack.shares.links, '标题') },
            { key: 'files', label: `文件（${pack.shares.files.length}）`,
              children: shareTab(pack.shares.files, '文件名') },
            { key: 'miniprograms', label: `小程序（${pack.shares.miniprograms.length}）`,
              children: shareTab(pack.shares.miniprograms, '名称') },
          ]}
        />
      </Card>

      <Drawer title={`话题样本：${sampleWord ?? ''}`} open={!!sampleWord} onClose={() => setSampleWord(null)}>
        <Typography.Paragraph type="secondary">
          样本消息 ID：
          {pack.topics.top_words.find((w) => w.word === sampleWord)?.sample_msg_ids.join('、')}
        </Typography.Paragraph>
        <Typography.Paragraph>
          可在终端用 wx-cli 定位原文：
          <Typography.Text code>
            wx-cli query {pack.name} --around-server-id &lt;消息ID&gt; --context 10
          </Typography.Text>
        </Typography.Paragraph>
      </Drawer>
    </Space>
  )
}
