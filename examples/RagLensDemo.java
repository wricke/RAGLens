import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;

// Run with JDK 17+ from the repository root: java examples/RagLensDemo.java
public class RagLensDemo {
    public static void main(String[] args) throws Exception {
        int port = args.length == 0 ? 8790 : Integer.parseInt(args[0]);
        // For Spring AI, serialize your actual Map with Jackson instead of interpolating text.
        String json = """
            {
              "source": "java",
              "query": "How do I invalidate the index cache?",
              "retrieved": ["index-2", "cache-1", "cache-1"],
              "reranked": ["cache-1", "index-2"],
              "context": ["index-2"],
              "citations": ["cache-1"]
            }
            """;
        HttpRequest request = HttpRequest.newBuilder()
            .uri(URI.create("http://127.0.0.1:" + port + "/api/v1/traces"))
            .timeout(Duration.ofSeconds(3))
            .header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(json, StandardCharsets.UTF_8))
            .build();
        HttpResponse<String> response = HttpClient.newHttpClient()
            .send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        if (response.statusCode() != 201) {
            throw new IllegalStateException("RAGLens " + response.statusCode() + " " + response.body());
        }
        System.out.println(response.body());
    }
}
