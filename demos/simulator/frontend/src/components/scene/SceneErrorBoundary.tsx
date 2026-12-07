import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  resetKey: string;
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

/**
 * Lightweight React error-recovery boundary around the 3D viewport so no unexpected
 * scene transition or WebGL error can silently white-screen the simulator.
 */
export class SceneErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "3D viewport error" };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Handled cleanly via fallback UI; avoids unmounting the HUD shell.
  }

  componentDidUpdate(prevProps: Props) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.hasError) {
      this.setState({ hasError: false, message: "" });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="glass-panel" style={{ margin: "96px auto", maxWidth: 420, padding: 16 }}>
          <div style={{ fontWeight: 700, marginBottom: 6 }}>3D Viewport Recovery</div>
          <p className="case-summary" style={{ marginBottom: 10 }}>
            {this.state.message}
          </p>
          <button
            type="button"
            className="btn-primary"
            onClick={() => this.setState({ hasError: false, message: "" })}
          >
            Reload Active Scene
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
