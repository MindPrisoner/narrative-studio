import { memo, useDeferredValue } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Model output is untrusted. Never load embedded images or execute HTML.
export const MarkdownOutput = memo(function MarkdownOutput({ text }: { text: string }) {
  const deferred = useDeferredValue(text)
  return <div className="markdownOutput">
    <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} components={{
      img: ({ alt }) => <span>{alt ? `[图片：${alt}]` : '[图片已省略]'}</span>,
      a: ({ href, children }) => href && /^https?:\/\//i.test(href)
        ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
        : <span>{children}</span>,
    }}>{deferred}</ReactMarkdown>
  </div>
})
