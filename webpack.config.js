/**
 * Webpack build for the Dash component bundle.
 *
 * Several settings here exist to make deck.gl-raster's decoder Web Worker
 * work when served by Dash. See docs/ARCHITECTURE.md ("Build gotchas") for
 * the symptoms each one fixes.
 */
const path = require('path');
const webpack = require('webpack');
const packagejson = require('./package.json');

const dashLibraryName = packagejson.name.replace(/-/g, '_');

module.exports = (env, argv) => {
    const mode = (argv && argv.mode) || 'production';
    const modeSuffix = mode === 'development' ? 'dev' : 'min';
    const mainFile = `${dashLibraryName}.${modeSuffix}.js`;

    return {
        mode,
        entry: {
            // The window.<lib> export lives on the main entry only. Set on
            // `output`, webpack would also append it to the decoder worker
            // chunk, where `window` does not exist.
            main: {
                import: './src/ts/index.ts',
                library: {name: dashLibraryName, type: 'window'},
            },
        },
        output: {
            path: path.resolve(__dirname, dashLibraryName),
            // The decoder worker is its own entry chunk; give it a separate,
            // stable name so Dash can register and serve it.
            filename: (pathData) =>
                pathData.chunk.name === 'main' ? mainFile : '[name].js',
            chunkFilename: '[name].js',
            // e.g. the LERC codec's .wasm: keep a readable, stable name.
            assetModuleFilename: '[name][ext]',
            clean: {
                // Only wipe what webpack emits; keep the Python sources and
                // the generated backend files.
                keep: /\.(py|json|typed)$|__pycache__/,
            },
        },
        // Source maps come from SourceMapDevToolPlugin below; enabling both
        // makes webpack emit every .map twice.
        devtool: false,
        externals: {
            react: 'React',
            'react-dom': 'ReactDOM',
            'prop-types': 'PropTypes',
        },
        resolve: {
            extensions: ['.ts', '.tsx', '.js', '.jsx', '.mjs'],
        },
        module: {
            parser: {
                javascript: {
                    // Inline dynamic imports (e.g. GeoTIFF codecs) so neither
                    // the main bundle nor the worker loads extra chunks.
                    dynamicImportMode: 'eager',
                },
            },
            rules: [
                {
                    // deck.gl 9 / deck.gl-raster are ESM with extensionless
                    // relative imports in places.
                    test: /\.m?js$/,
                    include: /node_modules/,
                    resolve: {fullySpecified: false},
                },
                {
                    // deck.gl-raster's 16 KB colormap sprite, inlined as a
                    // data URL so Dash has no extra file to serve.
                    test: /\.png$/,
                    type: 'asset/inline',
                },
                {
                    test: /\.[jt]sx?$/,
                    exclude: /node_modules/,
                    use: {loader: 'babel-loader'},
                },
            ],
        },
        optimization: {
            // No lazy chunks (use_async is deferred). The only extra chunk is
            // the decoder worker, which webpack splits out itself.
            splitChunks: false,
        },
        performance: {hints: false},
        plugins: [
            // WebpackDashDynamicImport is deliberately not used: it injects
            // document.currentScript lookups into every chunk, which crashes
            // the decoder worker. publicPath 'auto' resolves correctly on both
            // the page and the worker.
            new webpack.SourceMapDevToolPlugin({filename: '[file].map'}),
        ],
    };
};
