import React, { useState } from 'react';
import { ExternalLink, FileText, Paperclip } from 'lucide-react';
import './PortfolioSlideExtras.css';

export interface PdfAttachmentItem {
  id: string;
  name: string;
  url: string;
  sourceTitle: string;
}

interface Props {
  slideKind: string;
  imageUrl: string;
  imageCaption: string;
  tags: string[];
  refPdfName: string;
  refPdfUrl: string;
  pdfAttachments: PdfAttachmentItem[];
  onChangeCaption: (caption: string) => void;
  onChangeTags: (tags: string[]) => void;
  onSelectRefPdf: (name: string, url: string) => void;
}

export const PortfolioSlideExtras: React.FC<Props> = ({
  slideKind,
  imageUrl,
  imageCaption,
  tags,
  refPdfName,
  refPdfUrl,
  pdfAttachments,
  onChangeCaption,
  onChangeTags,
  onSelectRefPdf,
}) => {
  const [tagDraft, setTagDraft] = useState('');

  const commitTagsFromText = (raw: string) => {
    const pieces = raw
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);
    if (pieces.length === 0) return;
    const next = Array.from(new Set([...(tags || []), ...pieces]));
    onChangeTags(next);
    setTagDraft('');
  };

  return (
    <div className="port-extras-wrap">
      {slideKind === 'project' && (
        <div className="port-extras-field">
          <label htmlFor="port-slide-caption-input" className="port-extras-label">
            그림 설명 (캡션)
          </label>
          <input
            id="port-slide-caption-input"
            className="input"
            value={imageCaption}
            placeholder={
              imageUrl
                ? '그림 아래에 들어갈 한 줄 설명을 적어 주세요 (예: 양자화 전후 지연 비교 그래프)'
                : '먼저 위에서 증빙 이미지를 고르면 그림 아래에 이 설명이 함께 보여요'
            }
            onChange={(e) => onChangeCaption(e.target.value)}
          />
        </div>
      )}

      <div className="port-extras-field">
        <label htmlFor="port-slide-tag-input" className="port-extras-label">
          꼬리표 · 사용 기술 (누르거나 Enter · Space로 지울 수 있어요)
        </label>
        <div className="port-tags-row">
          {(tags || []).map((tg) => (
            <button
              key={tg}
              type="button"
              className="port-tag-chip"
              aria-label={`${tg} 꼬리표 지우기`}
              onClick={() => onChangeTags((tags || []).filter((x) => x !== tg))}
            >
              <span>#{tg}</span>
              <span aria-hidden="true">×</span>
            </button>
          ))}
          <input
            id="port-slide-tag-input"
            className="input port-tag-input"
            value={tagDraft}
            placeholder="+ 꼬리표 입력 후 Enter"
            onChange={(e) => setTagDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if ((e.key === 'Enter' || e.key === ',') && tagDraft.trim()) {
                e.preventDefault();
                commitTagsFromText(tagDraft);
              }
            }}
            onBlur={() => {
              if (tagDraft.trim()) commitTagsFromText(tagDraft);
            }}
          />
        </div>
      </div>

      {slideKind === 'project' && (
        <div className="port-extras-field">
          <div className="port-extras-label">
            <Paperclip size={12} aria-hidden="true" style={{ verticalAlign: '-2px', marginRight: 4 }} />
            연결한 경험의 첨부 PDF 자료 ({pdfAttachments.length}개)
          </div>
          {pdfAttachments.length === 0 ? (
            <div className="port-pdf-hint">
              연결한 경험에 첨부된 PDF 자료가 없어요. ‘내 경험’의 경험 카드에 PDF를 올려 두면 여기서 열어 보거나 참고 자료로 표기할 수 있어요.
            </div>
          ) : (
            <>
              <div className="port-pdf-hint">
                PDF 파일은 슬라이드 그림 칸에는 바로 넣을 수 없어 여기서 열어 보거나 슬라이드 아래에 참고 자료 이름으로 표기할 수 있어요. 그림으로 넣으려면 PDF의 원하는 쪽을 이미지(PNG)로 저장해 경험 카드에 올려 주세요.
              </div>
              <div className="port-pdf-list">
                {pdfAttachments.map((att) => {
                  const selected = Boolean(refPdfUrl && refPdfUrl === att.url) || Boolean(!refPdfUrl && refPdfName === att.name);
                  return (
                    <div key={att.id} className={`port-pdf-row ${selected ? 'is-selected' : ''}`}>
                      <div className="port-pdf-meta">
                        <FileText size={13} aria-hidden="true" />
                        <strong className="port-pdf-name">{att.name}</strong>
                        <span className="port-pdf-src">({att.sourceTitle})</span>
                      </div>
                      <div className="port-pdf-actions">
                        <a
                          href={att.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="port-pdf-link"
                          aria-label={`${att.name} 새 창에서 열기`}
                        >
                          <ExternalLink size={12} aria-hidden="true" /> 열기
                        </a>
                        <button
                          type="button"
                          className={`port-pdf-toggle ${selected ? 'is-active' : ''}`}
                          aria-pressed={selected}
                          onClick={() => (selected ? onSelectRefPdf('', '') : onSelectRefPdf(att.name, att.url))}
                        >
                          {selected ? '참고 자료 표기 중' : '슬라이드에 참고 표기'}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
