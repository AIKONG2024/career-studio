import React from 'react';

interface Props {
  /** 값이 바뀌면 다시 그려 본다(다른 카드 · 다른 지원처) */
  resetKey: string;
  message: string;
  /** 있으면 '이 초안 버리기'를 함께 보인다. 모양이 틀린 초안을 치울 길이다 */
  onDiscard?: () => Promise<unknown>;
  children: React.ReactNode;
}

/**
 * 오류 울타리. 옛 판이 저장한 AI 답은 칸의 모양이 다를 수 있다.
 * React 는 그리다 난 오류를 잡지 않으면 화면 전체를 비우므로, 그 자리만 알림으로 바꾼다.
 */
export class CardBoundary extends React.Component<Props, { failed: boolean; note: string }> {
  state = { failed: false, note: '' };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(prev: Props) {
    if (prev.resetKey !== this.props.resetKey && this.state.failed) {
      this.setState({ failed: false, note: '' });
    }
  }

  discard = async () => {
    try {
      await this.props.onDiscard?.();
    } catch (e) {
      this.setState({ note: e instanceof Error ? e.message : '버리지 못했어요.' });
    }
  };

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="panel" style={{ padding: 14, margin: '10px 0', gap: 8 }}>
        <div style={{ fontSize: 14 }}>{this.props.message}</div>
        {this.props.onDiscard && (
          <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={this.discard}>
            이 초안 버리기
          </button>
        )}
        {this.state.note && <div style={{ fontSize: 13 }}>{this.state.note}</div>}
      </div>
    );
  }
}
