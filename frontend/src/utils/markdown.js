import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import cpp from 'highlight.js/lib/languages/cpp'
import css from 'highlight.js/lib/languages/css'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import markdown from 'highlight.js/lib/languages/markdown'
import powershell from 'highlight.js/lib/languages/powershell'
import python from 'highlight.js/lib/languages/python'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import xml from 'highlight.js/lib/languages/xml'
import yaml from 'highlight.js/lib/languages/yaml'
import 'highlight.js/styles/github-dark.css'

hljs.registerLanguage('bash', bash)
hljs.registerLanguage('cpp', cpp)
hljs.registerLanguage('css', css)
hljs.registerLanguage('java', java)
hljs.registerLanguage('javascript', javascript)
hljs.registerLanguage('json', json)
hljs.registerLanguage('markdown', markdown)
hljs.registerLanguage('powershell', powershell)
hljs.registerLanguage('python', python)
hljs.registerLanguage('sql', sql)
hljs.registerLanguage('typescript', typescript)
hljs.registerLanguage('xml', xml)
hljs.registerLanguage('yaml', yaml)

const md = new MarkdownIt({
  html: false,
  linkify: true,
  typographer: true,
  breaks: true,
})

const defaultLinkOpen = md.renderer.rules.link_open || ((tokens, index, options, env, self) => {
  return self.renderToken(tokens, index, options)
})

md.renderer.rules.link_open = (tokens, index, options, env, self) => {
  tokens[index].attrSet('target', '_blank')
  tokens[index].attrSet('rel', 'noopener noreferrer')
  return defaultLinkOpen(tokens, index, options, env, self)
}

md.renderer.rules.table_open = () => '<div class="table-scroll"><table>'
md.renderer.rules.table_close = () => '</table></div>'

md.renderer.rules.fence = (tokens, index) => {
  const token = tokens[index]
  const rawLanguage = token.info.trim().split(/\s+/)[0]
  const language = /^[A-Za-z0-9_+-]+$/.test(rawLanguage) ? rawLanguage : ''
  let highlighted

  if (language && hljs.getLanguage(language)) {
    highlighted = hljs.highlight(token.content, { language, ignoreIllegals: true }).value
  } else if (token.content.trim()) {
    highlighted = hljs.highlightAuto(token.content).value
  } else {
    highlighted = ''
  }

  const label = md.utils.escapeHtml(language || 'code')
  const languageClass = language ? ` language-${md.utils.escapeHtml(language)}` : ''

  return `<div class="code-shell">
    <div class="code-toolbar">
      <span>${label}</span>
      <button type="button" class="code-copy" data-copy-code aria-label="Copy code">
        <svg viewBox="0 0 24 24" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
        <span>Copy</span>
      </button>
    </div>
    <pre><code class="hljs${languageClass}">${highlighted}</code></pre>
  </div>`
}

export function renderMarkdown(content) {
  return md.render(content || '')
}
