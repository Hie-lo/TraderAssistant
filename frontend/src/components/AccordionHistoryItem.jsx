import React, { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import SimpleMarkdown from './SimpleMarkdown';

const AccordionHistoryItem = ({ item }) => {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className="bg-gray-950 border border-gray-800 rounded-xl overflow-hidden transition-colors hover:border-gray-700/80">
      <button
        type="button"
        dir="ltr"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        className="w-full flex items-center justify-between gap-3 px-3.5 py-2.5 text-left transition-colors hover:bg-gray-900/70"
      >
        <span className="font-mono text-[11px] text-gray-400 shrink-0">
          {item.createdAt}
        </span>

        <span className="flex items-center gap-2 min-w-0">
          <span className="font-mono text-xs font-bold text-amber-300 truncate">
            {item.symbol} - {item.timeframe}
          </span>
          <ChevronDown
            size={14}
            className={`text-gray-400 shrink-0 transition-transform duration-200 ${
              isOpen ? 'rotate-180 text-violet-300' : ''
            }`}
          />
        </span>
      </button>

      {isOpen && (
        <div dir="rtl" className="px-3.5 pb-3.5 pt-2.5 border-t border-gray-800/80 bg-gray-950/60">
          <SimpleMarkdown content={item.responseContent} />
        </div>
      )}
    </div>
  );
};

export default AccordionHistoryItem;
