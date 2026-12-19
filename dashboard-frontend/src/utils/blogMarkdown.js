// Simple markdown renderer (tables, headings, bold, links, lists, code, hr)
export function renderMarkdown(text) {
  let html = text
    // Escape HTML
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    // Tables
    .replace(/^\|(.+)\|\s*$/gm, (match, content) => {
      const cells = content.split('|').map(c => c.trim());
      if (cells.every(c => /^:?-+:?$/.test(c))) {
        return '<!-- table separator -->';
      }
      return `<tr>${cells.map(c => `<td>${c}</td>`).join('')}</tr>`;
    })
    .replace(/<!-- table separator -->\n?/g, '')
    // Remove separator markers before grouping rows into one scrollable table.
    .replace(/((?:<tr>.*<\/tr>\n?)+)/g, '<div class="my-4 overflow-x-auto"><table>$1</table></div>')
    // First row of each table to th
    .replace(/<table><tr>(.*?)<\/tr>/g, (match, cells) => {
      const ths = cells.replace(/<td>/g, '<th>').replace(/<\/td>/g, '</th>');
      return `<table><thead><tr>${ths}</tr></thead><tbody>`;
    })
    .replace(/<\/table>/g, '</tbody></table>')
    // Horizontal rules
    .replace(/^---+$/gm, '<hr />')
    // Headers
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')
    // Bold
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    // Links
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>')
    // Inline code
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    // Unordered lists
    .replace(/^- (.+)$/gm, '<li>$1</li>')
    .replace(/((?:<li>.*<\/li>\n?)+)/g, '<ul>$1</ul>')
    // Numbered lists
    .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
    // Exclude <div> so the scroll wrapper around tables is not nested in a paragraph.
    .replace(/^(?!<[hupolta]|<li|<hr|<div|<\/|$)(.+)$/gm, '<p>$1</p>')
    // Clean up empty paragraphs
    .replace(/<p>\s*<\/p>/g, '')
    // Fix nested issues
    .replace(/<\/ul>\n<ul>/g, '');

  return html;
}
