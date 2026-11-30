import React from 'react';

const renderInline = (line) => {
  const parts = String(line).split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx} className="text-amber-200 font-bold">{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          dir="ltr"
          className="px-1 py-0.5 mx-0.5 rounded bg-gray-800 text-emerald-300 font-mono text-[11px]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
};

export default function SimpleMarkdown({ content }) {
  return (
    <div className="space-y-2 text-xs text-gray-200 leading-relaxed text-right">
      {String(content || '')
        .split('\n')
        .map((rawLine, idx) => {
          const line = rawLine.trim();
          if (!line) return <div key={idx} className="h-1" />;
          if (line.startsWith('### ')) {
            return (
              <h4 key={idx} className="text-xs font-extrabold text-amber-300 pt-1 border-b border-gray-800/80 pb-1">
                {line.slice(4)}
              </h4>
            );
          }
          if (line.startsWith('- ') || line.startsWith('* ') || /^\d+\.\s/.test(line)) {
            const clean = line.replace(/^([-*]|\d+\.)\s+/, '');
            return (
              <div key={idx} className="flex items-start gap-1.5 pr-1">
                <span className="text-violet-400 mt-0.5">•</span>
                <p className="flex-1">{renderInline(clean)}</p>
              </div>
            );
          }
          return <p key={idx}>{renderInline(line)}</p>;
        })}
    </div>
  );
}
