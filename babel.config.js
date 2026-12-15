module.exports = {
    presets: [
        ['@babel/preset-env', {targets: 'defaults and supports webgl2'}],
        ['@babel/preset-react', {runtime: 'classic'}],
        '@babel/preset-typescript',
    ],
};
