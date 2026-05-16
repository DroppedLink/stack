import { Component, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('[ErrorBoundary] caught error:', error, info.componentStack);
  }

  private handleReload = () => {
    this.setState({ hasError: false, error: null });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full items-center justify-center p-8">
          <div className="w-full max-w-lg rounded-lg border border-red-200 dark:border-red-800 bg-white dark:bg-gray-900 p-6 text-center">
            <div className="mb-3 text-3xl">Something went wrong</div>
            <p className="mb-4 text-sm text-gray-500 dark:text-gray-400">
              This view encountered an unexpected error. Other views are unaffected.
            </p>
            <pre className="mb-4 max-h-48 overflow-auto rounded bg-gray-100 dark:bg-gray-950 p-3 text-left text-xs text-red-600 dark:text-red-400">
              {this.state.error?.message ?? 'Unknown error'}
            </pre>
            <button
              onClick={this.handleReload}
              className="rounded-lg bg-gray-200 dark:bg-gray-700 px-4 py-2 text-sm font-medium text-gray-900 dark:text-white transition-colors hover:bg-gray-300 dark:hover:bg-gray-600"
            >
              Reload this view
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
