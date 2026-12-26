import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

export const Prose = ({ children }: { children: string }) => (
  <div className="prose-answer leading-[1.8] wrap-anywhere">
    <Markdown
      remarkPlugins={[remarkGfm]}
      disallowedElements={['img']}
      components={{ a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer" className="text-accent underline">{children}</a> }}
    >
      {children}
    </Markdown>
  </div>
)
