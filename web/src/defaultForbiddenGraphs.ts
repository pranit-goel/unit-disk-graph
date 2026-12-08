const shippedDefaults = {
  version: 1,
  forbidden: [
    {
      name: 'K2,3',
      n: 5,
      edges: [
        [0, 2],
        [0, 3],
        [1, 2],
        [1, 3],
        [2, 4],
        [3, 4],
      ],
    },
    {
      name: 'K1,6',
      n: 7,
      edges: [
        [0, 1],
        [0, 2],
        [0, 3],
        [0, 4],
        [0, 5],
        [0, 6],
      ],
    },
  ],
}

export default shippedDefaults

