// Run after npm ci in EchoTown/web. All compiled branch assets stay in extension.
const path = require('node:path');
const web = path.resolve(__dirname, '../../EchoTown/web');
const esbuild = require(require.resolve('esbuild',{paths:[web]}));
esbuild.buildSync({
  entryPoints:[path.join(__dirname,'town.tsx')],
  outfile:path.resolve(__dirname,'../bridge/town.js'),
  bundle:true, format:'esm', jsx:'automatic', minify:true,
  nodePaths:[path.join(web,'node_modules')],
  define:{'process.env.NODE_ENV':'"production"'}
});
