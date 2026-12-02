import { StatusBar } from 'expo-status-bar';
import { useEffect, useRef, useState } from 'react';
import { BackHandler, Linking, StyleSheet, Text, View } from 'react-native';
import { WebView } from 'react-native-webview';
import type { ComponentType } from 'react';

const WEB_URL = process.env.EXPO_PUBLIC_WEB_URL ?? 'http://192.168.1.177:5173';

export default function App() {
  const WebViewComponent = WebView as unknown as ComponentType<any>;
  const webView = useRef<any>(null);
  const [canGoBack, setCanGoBack] = useState(false);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => {
      if (canGoBack) {
        webView.current?.goBack();
        return true;
      }
      return false;
    });
    return () => subscription.remove();
  }, [canGoBack]);

  if (hasError) {
    return (
      <View style={styles.errorContainer}>
        <StatusBar style="light" />
        <Text style={styles.errorTitle}>Unable to connect</Text>
        <Text style={styles.errorText}>
          Keep this phone and the web server on the same Wi-Fi network, then try again.
        </Text>
        <Text
          style={styles.retry}
          onPress={() => {
            setHasError(false);
          }}
        >
          Retry
        </Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <StatusBar style="dark" />
      <WebViewComponent
        ref={webView}
        source={{ uri: WEB_URL }}
        style={styles.webview}
        onNavigationStateChange={(state: { canGoBack: boolean }) => setCanGoBack(state.canGoBack)}
        onError={() => setHasError(true)}
        onHttpError={() => setHasError(true)}
        onShouldStartLoadWithRequest={(request: { url: string }) => {
          if (!request.url.startsWith('http://192.168.1.177:') && !request.url.startsWith(WEB_URL)) {
            void Linking.openURL(request.url);
            return false;
          }
          return true;
        }}
        javaScriptEnabled
        domStorageEnabled
        sharedCookiesEnabled
        cacheEnabled
        allowsBackForwardNavigationGestures
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#edf4ef' },
  webview: { flex: 1, backgroundColor: '#edf4ef' },
  errorContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 28,
    backgroundColor: '#16382d',
  },
  errorTitle: { color: '#ffffff', fontSize: 28, fontWeight: '800' },
  errorText: {
    marginTop: 10,
    maxWidth: 330,
    color: '#b9ccc4',
    textAlign: 'center',
    lineHeight: 22,
  },
  retry: {
    marginTop: 24,
    borderRadius: 12,
    paddingHorizontal: 28,
    paddingVertical: 13,
    overflow: 'hidden',
    backgroundColor: '#ffffff',
    color: '#1d6048',
    fontWeight: '800',
  },
});
