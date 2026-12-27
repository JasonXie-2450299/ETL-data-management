import java.nio.file.*;
import org.neo4j.harness.*;
import org.neo4j.configuration.GraphDatabaseSettings;
import org.neo4j.configuration.connectors.*;
import org.neo4j.configuration.helpers.SocketAddress;
public class GraphLab {
  public static void main(String[] args) throws Exception {
    Path group=Path.of(args[0]).toAbsolutePath();
    Files.createDirectory(group);
    try (Neo4j db=Neo4jBuilders.newInProcessBuilder(group)
        .withConfig(GraphDatabaseSettings.pagecache_memory,512L*1024*1024)
        .withConfig(HttpConnector.enabled,false)
        .withConfig(HttpsConnector.enabled,false)
        .withConfig(BoltConnector.enabled,true)
        .withConfig(BoltConnector.listen_address,new SocketAddress("127.0.0.1",0))
        .build()){
      Files.writeString(group.resolve("bolt.uri"),db.boltURI().toString());
      System.out.println("READY "+db.boltURI());
      while(!Files.exists(group.resolve("finish"))){Thread.sleep(1000);}
    }
    System.out.println("CLOSED");
  }
}
