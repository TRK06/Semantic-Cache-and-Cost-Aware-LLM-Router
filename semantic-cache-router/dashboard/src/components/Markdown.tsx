import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeHighlight from 'rehype-highlight';

export function Markdown({content}: {content: string}) {
  return <div className="markdown">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeHighlight]}
      components={{
        a: ({node,...props}) => <a {...props} target="_blank" rel="noreferrer noopener" />,
        table: ({children,...props}) => <div className="table-scroll"><table {...props}>{children}</table></div>,
      }}
    >{content}</ReactMarkdown>
  </div>;
}
